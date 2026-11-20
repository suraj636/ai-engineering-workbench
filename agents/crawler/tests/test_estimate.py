from fastapi.testclient import TestClient

from backend.models.crawler_models import CrawlOptions
from main import create_app


def test_estimate_maps_site_and_prices_three_tiers(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        response = client.post(
            "/api/crawl/estimate",
            json={"homepage_url": "https://example.test/"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()

        assert payload["sampled_pages"] >= 2
        assert payload["discovered_links"] >= 2
        profiles = payload["profiles"]
        assert [p["key"] for p in profiles] == ["minimal", "medium", "full"]

        minimal = profiles[0]
        assert minimal["options"]["max_depth"] == 1
        assert minimal["options"]["max_pages"] == 400
        assert minimal["options"]["discover_sitemaps"] is False
        assert minimal["route"] == "nlp"
        assert minimal["pages"] == 3
        assert minimal["time_low_seconds"] > 0
        assert minimal["time_high_seconds"] > minimal["time_low_seconds"]

        full = profiles[2]
        assert full["options"]["scan_full_page"] is True
        assert full["options"]["dynamic_content"] is True
        assert full["options"]["page_content_cap_chars"] == 0
        assert full["options"]["max_pages"] >= minimal["options"]["max_pages"]

        nodes = payload["nodes"]
        home = next(node for node in nodes if node["depth"] == 0)
        assert home["sampled"] is True
        assert home["estimated_tokens"] > 0
        assert payload["edges"], "link graph should contain parent-child edges"
        assert all(edge["source"] != edge["target"] for edge in payload["edges"])


def test_estimate_rejects_invalid_url(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        response = client.post(
            "/api/crawl/estimate", json={"homepage_url": "not-a-url"}
        )
        assert response.status_code == 422


def test_estimate_reports_unfetchable_homepage(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        response = client.post(
            "/api/crawl/estimate", json={"homepage_url": "https://missing.test/"}
        )
        assert response.status_code == 502
        assert "Homepage" in response.json()["detail"]


def test_estimate_blocked_until_ready(runtime) -> None:
    with TestClient(create_app(runtime)) as client:
        runtime._components["crawl4ai"].ready = False
        response = client.post(
            "/api/crawl/estimate", json={"homepage_url": "https://example.test/"}
        )
        assert response.status_code == 503


def test_crawl_options_expose_tier_controls(settings) -> None:
    options = CrawlOptions()
    assert options.discover_sitemaps is False
    assert options.scan_full_page is False
    defaults = settings.crawl_defaults()
    assert "discover_sitemaps" in defaults
    assert "scan_full_page" in defaults
