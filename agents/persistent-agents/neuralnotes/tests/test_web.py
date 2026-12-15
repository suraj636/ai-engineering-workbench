from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.config import SourceConfig
from app.scheduler import AlwaysOnScheduler
from app.service import NeuralNotesService
from app.web import create_app

from .conftest import FakeFetcher, RecordingLLM, make_entry, make_settings, simple_sources


def make_client(tmp_path):
    entry = make_entry(
        "alpha",
        "Alpha Blog",
        "Fresh alert",
        "https://alpha.example/blog/fresh",
    )
    fetcher = FakeFetcher({"alpha": [entry]})
    llm = RecordingLLM()
    settings = make_settings(
        tmp_path,
        baseline_on_first_poll=False,
        digest_time="23:00",
    )
    sources = simple_sources(
        alerts=[SourceConfig(id="alpha", name="Alpha Blog", url="https://alpha.example/blog")],
        digests=[SourceConfig(id="beta", name="Beta Notes", url="https://beta.example/", feed_url="https://beta.example/feed.xml")],
    )
    service = NeuralNotesService(settings, fetcher=fetcher, llm=llm, sources=sources)
    app = create_app(settings=settings, service=service)
    return TestClient(app), service


def test_dashboard_feedback_submission_and_status_api(tmp_path) -> None:
    client, service = make_client(tmp_path)
    with client:
        assert client.get("/health").json()["status"] == "ok"

        poll = service.poll_alerts()
        assert poll.stats["emails"] == 1
        email = service.store.list_emails()[0]
        token = email["token"]

        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert "NeuralNotes" in dashboard.text
        assert "Latest Dispatches" in dashboard.text
        assert "Standing Goal" in dashboard.text
        assert "Evals &amp; Traces" in dashboard.text
        assert email["subject"] in dashboard.text

        landing = client.get(f"/feedback/{token}")
        assert landing.status_code == 200
        assert email["subject"] in landing.text
        assert "Send Feedback" in landing.text

        submitted = client.post(
            f"/feedback/{token}",
            data={
                "tags": ["too_long", "too_technical"],
                "note": "Keep it short and concrete.",
                "item_0": "more",
            },
            follow_redirects=False,
        )
        assert submitted.status_code == 303
        assert submitted.headers["location"].endswith("?saved=1#memory")
        saved_page = client.get(f"/feedback/{token}?saved=1")
        assert saved_page.status_code == 200
        assert "Feedback saved." in saved_page.text
        assert "Keep it short and concrete." in saved_page.text

        feedback = service.store.list_feedback()
        assert len(feedback) == 1
        assert set(feedback[0]["tags"]) == {"too_long", "too_technical"}
        memory = service.memory.snapshot()
        assert any("shorter and denser" in item for item in memory["directives"])
        assert memory["liked_articles"] == ["Fresh alert"]

        status = client.get("/api/status").json()
        assert status["memory"]["liked_articles"] == ["Fresh alert"]
        assert status["counts"]["emails"] == 1
        assert status["goal"]["statement"]
        assert status["traces"]
        assert status["audit"]

        traces_response = client.get("/api/traces?kind=feedback")
        assert traces_response.status_code == 200
        assert any(row["kind"] == "feedback" for row in traces_response.json()["data"])
        assert client.get("/api/evals").status_code == 200
        audit_response = client.get("/api/audit")
        assert audit_response.status_code == 200
        assert any(row["action"] == "feedback_submitted" for row in audit_response.json()["data"])

        preview = client.get(f"/emails/{token}")
        assert preview.status_code == 200
        assert "Feedback slip" in preview.text

        assert client.get("/feedback/not-a-token").status_code == 404
        assert client.get("/artifacts/..%2F..%2Fsecret.txt").status_code == 404


def test_scheduler_due_checks_and_catch_up(tmp_path) -> None:
    settings = make_settings(tmp_path, digest_time="23:00", alerts_poll_minutes=15)
    sources = simple_sources(
        alerts=[SourceConfig(id="alpha", name="Alpha Blog", url="https://alpha.example/blog")],
        digests=[SourceConfig(id="beta", name="Beta Notes", feed_url="https://beta.example/feed.xml")],
    )
    service = NeuralNotesService(
        settings,
        fetcher=FakeFetcher({"alpha": [], "beta": []}),
        llm=RecordingLLM(),
        sources=sources,
    )

    before = datetime(2026, 12, 15, 22, 30, tzinfo=settings.tz)
    after = datetime(2026, 12, 15, 23, 5, tzinfo=settings.tz)
    scheduler_before = AlwaysOnScheduler(service, settings, clock=lambda: before)
    assert scheduler_before.digest_due() is False
    assert scheduler_before.alerts_due() is True

    scheduler_after = AlwaysOnScheduler(service, settings, clock=lambda: after)
    assert scheduler_after.digest_due() is True
    service.store.set_state("last_digest_date", "2026-12-15")
    assert scheduler_after.digest_due() is False
    assert scheduler_after.next_digest_at().date() == datetime(2026, 12, 16).date()
    assert scheduler_after.dream_due() is True
    service.store.set_state("last_dream_date", "2026-12-15")
    assert scheduler_after.dream_due() is False

    service.pause()
    import asyncio

    tick_result = asyncio.run(scheduler_after.tick())
    assert tick_result == {"paused": True}
