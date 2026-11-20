from fastapi.testclient import TestClient

from backend.models.crawler_models import JobStatus
from main import create_app


def test_mock_crawl_end_to_end_creates_one_knowledgebase(runtime, settings) -> None:
    app = create_app(runtime)
    with TestClient(app) as client:
        readiness = client.get("/api/health/ready")
        assert readiness.status_code == 200
        assert readiness.json()["ready"] is True

        started = client.post(
            "/api/crawl/start",
            json={"homepage_url": "https://example.test/"},
        )
        assert started.status_code == 202
        job_id = started.json()["job_id"]

        status = client.get(f"/api/crawl/{job_id}/status")
        assert status.status_code == 200
        payload = status.json()
        assert payload["status"] == JobStatus.COMPLETED.value
        assert payload["progress"]["crawled"] == 3
        assert payload["route"] == "nlp"

        knowledgebase = client.get(f"/api/crawl/{job_id}/knowledgebase")
        assert knowledgebase.status_code == 200
        assert knowledgebase.json()["markdown"].count("\n# ") == 0
        assert "https://example.test/materials" in knowledgebase.json()["markdown"]

        downloaded = client.get(f"/api/crawl/{job_id}/download")
        assert downloaded.status_code == 200
        assert downloaded.headers["content-type"].startswith("text/markdown")

        history = client.get("/api/crawl/history")
        assert history.status_code == 200
        assert history.json()["total"] == 1
        assert len(list(settings.knowledgebases_dir.glob("*.md"))) == 1
        assert len(list(settings.jobs_dir.glob("*.json"))) == 1


def test_crawl_status_exposes_live_graph(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        started = client.post(
            "/api/crawl/start", json={"homepage_url": "https://example.test/"}
        )
        job_id = started.json()["job_id"]
        payload = client.get(f"/api/crawl/{job_id}/status").json()
        graph = payload["graph"]
        assert graph, "job graph should be populated"
        assert any(node["depth"] == 0 for node in graph)
        assert any(node["parent"] for node in graph)


def test_profiles_endpoint_needs_no_preview(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        response = client.get("/api/crawl/profiles")
        assert response.status_code == 200
        payload = response.json()
        assert [p["key"] for p in payload["profiles"]] == ["minimal", "medium", "full"]
        assert payload["profiles"][0]["pages"] == 400
        assert payload["notes"]


def test_api_reports_not_found_for_unknown_job(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        response = client.get("/api/crawl/not-a-valid-id/status")
        assert response.status_code == 404


def test_large_source_still_completes_without_model(runtime, settings) -> None:
    root = runtime.crawler.pages["https://example.test/"]
    root["text"] += "\n\n" + (
        "The field notebook keeps a clear record of each observation and includes "
        "practical notes about paper, cover, field use, and care. "
    ) * 260
    with TestClient(create_app(runtime)) as client:
        response = client.post(
            "/api/crawl/start",
            json={
                "homepage_url": "https://example.test/",
                "options": {"max_depth": 2, "max_pages": 10, "concurrency": 2},
            },
        )
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        status = client.get(f"/api/crawl/{job_id}/status").json()
        assert status["route"] == "nlp"
        assert status["progress"]["estimated_tokens"] > 1000
        assert status["status"] == "completed"
        assert status["knowledgebase_filename"]
        assert len(list(settings.knowledgebases_dir.glob("*.md"))) == 1


def test_job_start_is_blocked_until_runtime_ready(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        runtime._components["crawl4ai"].ready = False
        response = client.post(
            "/api/crawl/start",
            json={"homepage_url": "https://example.test/"},
        )
        assert response.status_code == 503
