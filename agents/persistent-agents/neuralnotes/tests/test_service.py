from __future__ import annotations

import json
from pathlib import Path

from app.config import SourceConfig
from app.policy import Policy, PolicyConfig
from app.service import PolicyBlockedError, NeuralNotesService

from .conftest import (
    FailingOnceLLM,
    FakeFetcher,
    RecordingLLM,
    make_entry,
    make_settings,
    recent_entry,
    simple_sources,
)


def build_service(tmp_path, fetcher, llm, **settings_overrides):
    settings = make_settings(tmp_path, **settings_overrides)
    service = NeuralNotesService(
        settings,
        fetcher=fetcher,
        llm=llm,
        sources=simple_sources(),
    )
    return service, settings


def test_alert_poll_baselines_then_mails_only_new_items(tmp_path) -> None:
    old = make_entry(
        "alpha",
        "Alpha Blog",
        "Existing article",
        "https://alpha.example/blog/existing",
    )
    new = make_entry(
        "alpha",
        "Alpha Blog",
        "Fresh article",
        "https://alpha.example/blog/fresh",
    )
    fetcher = FakeFetcher({"alpha": [old]})
    llm = RecordingLLM()
    service, settings = build_service(tmp_path, fetcher, llm)

    first = service.poll_alerts()
    assert first.status == "ok"
    assert first.stats["baselined"] == 1
    assert first.stats["emails"] == 0
    assert service.store.count_emails() == 0
    assert len(llm.calls) == 0

    fetcher.entries_by_source["alpha"] = [new, old]
    second = service.poll_alerts()
    assert second.status == "ok"
    assert second.stats["new"] == 1
    assert second.stats["emails"] == 1
    emails = service.store.list_emails()
    assert len(emails) == 1
    email = service.store.get_email_by_token(emails[0]["token"])
    assert email["kind"] == "alert"
    assert "Fresh article" in email["subject"]
    assert "/feedback/" in email["html_body"]
    assert Path(email["artifact_path"]).exists()
    assert email["artifact_path"].startswith(str(settings.outbox_dir))
    assert service.store.get_article_by_canonical("alerts", new.canonical_url)["status"] == "sent"

    third = service.poll_alerts()
    assert third.stats["emails"] == 0
    assert service.store.count_emails() == 1
    assert len(llm.calls) == 1
    assert llm.calls[0]["task_key"].startswith("alert:")


def test_failed_alert_is_retried_on_next_poll(tmp_path) -> None:
    fetcher = FakeFetcher({"alpha": []})
    llm = FailingOnceLLM()
    service, _ = build_service(tmp_path, fetcher, llm)
    service.poll_alerts()  # baseline empty source

    entry = make_entry("alpha", "Alpha Blog", "Retry me", "https://alpha.example/blog/retry")
    fetcher.entries_by_source["alpha"] = [entry]
    first = service.poll_alerts()
    assert first.stats["emails"] == 0
    article = service.store.get_article_by_canonical("alerts", entry.canonical_url)
    assert article["status"] == "pending"
    assert article["attempts"] == 1

    second = service.poll_alerts()
    assert second.stats["emails"] == 1
    article = service.store.get_article_by_canonical("alerts", entry.canonical_url)
    assert article["status"] == "sent"
    assert article["attempts"] == 1


def test_digest_recovers_analyzed_articles_after_synthesis_failure(tmp_path) -> None:
    class FailDigestOnce(RecordingLLM):
        def __init__(self):
            super().__init__()
            self.failed = False

        def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
            if not self.failed and "TASK: DAILY_DIGEST" in user:
                self.failed = True
                self.calls.append({"system": system, "user": user, "model": model, "task_key": task_key})
                return "invalid json"
            return super().generate(system=system, user=user, model=model, task_key=task_key)

    entry = recent_entry(title="Recovered article", url="https://beta.example/p/recovered")
    fetcher = FakeFetcher({"beta": [entry]})
    llm = FailDigestOnce()
    service, _ = build_service(tmp_path, fetcher, llm)
    first = service.run_digest(force=True)
    assert first.status == "error"
    assert service.store.count_emails() == 0
    article = service.store.get_article_by_canonical("digests", entry.canonical_url)
    assert article["status"] == "analyzed"

    second = service.run_digest(force=True)
    assert second.status == "ok"
    assert second.stats["articles"] == 1
    assert service.store.count_emails() == 1
    assert service.store.get_article_by_canonical("digests", entry.canonical_url)["status"] == "included"


def test_digest_analyses_articles_saves_notes_and_learns_from_feedback(tmp_path) -> None:
    first_entry = recent_entry(
        title="KV Cache Engineering",
        url="https://beta.example/p/kv-cache",
        hours_ago=2,
    )
    second_entry = recent_entry(
        title="MoE Inference",
        url="https://beta.example/p/moe-inference",
        hours_ago=1,
    )
    old_entry = recent_entry(
        title="Old article",
        url="https://beta.example/p/old",
        hours_ago=72,
    )
    fetcher = FakeFetcher({"beta": [first_entry, second_entry, old_entry]})
    llm = RecordingLLM()
    service, settings = build_service(tmp_path, fetcher, llm, digest_min_articles=1)

    result = service.run_digest(force=True)
    assert result.status == "ok"
    assert result.stats["articles"] == 2
    assert result.stats["emails"] == 1
    detailed = Path(result.stats["detailed_analysis_path"])
    assert detailed.exists()
    detailed_text = detailed.read_text(encoding="utf-8")
    assert "KV Cache Engineering" in detailed_text
    assert "MoE Inference" in detailed_text
    assert "Old article" not in detailed_text

    emails = service.store.list_emails()
    assert len(emails) == 1
    digest_email = service.store.get_email_by_token(emails[0]["token"])
    assert digest_email["kind"] == "digest"
    assert "Feedback slip" in digest_email["html_body"]
    assert "Key takeaways" in digest_email["html_body"]
    assert len(digest_email["article_meta"]) == 2
    assert digest_email["article_urls"] == [
        "https://beta.example/p/moe-inference",
        "https://beta.example/p/kv-cache",
    ]
    assert all("No explicit style feedback yet" in call["user"] for call in llm.calls)
    assert service.store.get_state("last_digest_date") is not None
    assert service.store.get_article_by_canonical("digests", first_entry.canonical_url)["status"] == "included"

    # Reader feedback changes the prompt context for the next run.
    token = digest_email["token"]
    service.store.add_feedback(
        email_id=digest_email["id"],
        token=token,
        tags=["too_long"],
        note="Cut the throat-clearing and focus on benchmarks.",
        items=[("https://beta.example/p/kv-cache", "KV Cache Engineering", "more")],
    )
    service.memory.refresh()
    third_entry = recent_entry(
        title="Speculative Decoding",
        url="https://beta.example/p/speculative",
        hours_ago=0.2,
    )
    fetcher.entries_by_source["beta"] = [third_entry]
    second_result = service.run_digest(force=True)
    assert second_result.status == "ok"
    assert second_result.stats["articles"] == 1
    assert "shorter and denser" in llm.calls[-1]["user"]
    assert "Cut the throat-clearing" in llm.calls[-1]["user"]
    assert "KV Cache Engineering" in llm.calls[-1]["user"]

    # A second run with no new articles is a quiet skip, not an empty email.
    conflict_count = service.store.count_emails()
    fetcher.entries_by_source["beta"] = []
    quiet = service.run_digest(force=False)
    assert quiet.status == "skipped"
    assert service.store.count_emails() == conflict_count


def test_digest_selects_six_to_ten_articles_balanced_across_sources(tmp_path) -> None:
    from app.config import SourcesConfig

    sources = SourcesConfig(
        alerts=[SourceConfig(id=f"a{i}", name=f"Alert {i}", url=f"https://a{i}.example/news") for i in range(4)],
        digests=[
            SourceConfig(id="b1", name="Beta One", feed_url="https://b1.example/feed"),
            SourceConfig(id="b2", name="Beta Two", feed_url="https://b2.example/feed"),
        ],
    )
    entries_by_source = {
        source.id: [
            recent_entry(
                source_id=source.id,
                source_name=source.name,
                title=f"{source.name} story {n}",
                url=f"https://{source.id}.example/story-{n}",
                hours_ago=n * 0.1 + 0.2,
            )
            for n in range(5)
        ]
        for source in [*sources.alerts, *sources.digests]
    }
    fetcher = FakeFetcher(entries_by_source)
    llm = RecordingLLM()
    service = NeuralNotesService(
        make_settings(tmp_path, baseline_on_first_poll=True),
        fetcher=fetcher,
        llm=llm,
        sources=sources,
    )
    result = service.run_digest(force=True)
    assert result.status == "ok"
    assert 6 <= result.stats["articles"] <= 10
    assert result.stats["articles"] == 10
    assert len(result.stats["sources_used"]) == 6
    email = service.store.get_email_by_token(service.store.list_emails()[0]["token"])
    assert 6 <= len(email["article_meta"]) <= 10
    sources_in_email = {meta["source"] for meta in email["article_meta"]}
    assert len(sources_in_email) == 6


def test_digest_backfills_below_minimum_across_sources(tmp_path) -> None:
    from app.config import SourcesConfig

    sources = SourcesConfig(
        alerts=[SourceConfig(id="alpha", name="Alpha", url="https://alpha.example/news")],
        digests=[SourceConfig(id="beta", name="Beta", feed_url="https://beta.example/feed")],
    )
    entries_by_source = {
        "alpha": [
            recent_entry(source_id="alpha", source_name="Alpha", title="Alpha fresh", url="https://alpha.example/fresh", hours_ago=1),
            recent_entry(source_id="alpha", source_name="Alpha", title="Alpha old", url="https://alpha.example/old", hours_ago=48),
            recent_entry(source_id="alpha", source_name="Alpha", title="Alpha older", url="https://alpha.example/older", hours_ago=72),
        ],
        "beta": [
            recent_entry(source_id="beta", source_name="Beta", title="Beta fresh", url="https://beta.example/fresh", hours_ago=2),
            recent_entry(source_id="beta", source_name="Beta", title="Beta old", url="https://beta.example/old", hours_ago=48),
            recent_entry(source_id="beta", source_name="Beta", title="Beta older", url="https://beta.example/older", hours_ago=72),
        ],
    }
    fetcher = FakeFetcher(entries_by_source)
    service = NeuralNotesService(
        make_settings(tmp_path),
        fetcher=fetcher,
        llm=RecordingLLM(),
        sources=sources,
    )
    result = service.run_digest(force=True)
    assert result.status == "ok"
    assert result.stats["articles"] == 6
    assert set(result.stats["sources_used"]) == {"Alpha", "Beta"}


def test_poll_alerts_without_baseline_mails_existing_items(tmp_path) -> None:
    entry = make_entry("alpha", "Alpha Blog", "Existing article", "https://alpha.example/blog/existing")
    fetcher = FakeFetcher({"alpha": [entry]})
    llm = RecordingLLM()
    service, _ = build_service(tmp_path, fetcher, llm, baseline_on_first_poll=False)
    result = service.poll_alerts()
    assert result.status == "ok"
    assert result.stats["emails"] == 1
    assert service.store.count_emails() == 1


def test_jobs_record_traces_evals_audit_and_goal_metrics(tmp_path) -> None:
    entry = make_entry("alpha", "Alpha Blog", "Observed article", "https://alpha.example/blog/observed")
    fetcher = FakeFetcher({"alpha": [entry]})
    llm = RecordingLLM()
    service, _ = build_service(tmp_path, fetcher, llm, baseline_on_first_poll=False)
    result = service.poll_alerts()
    assert result.status == "ok"

    trace_kinds = {row["kind"] for row in service.store.list_traces(limit=50)}
    assert {"job", "tool_call", "llm_call", "email", "eval"}.issubset(trace_kinds)
    audit_actions = {row["action"] for row in service.store.list_audit_events(limit=50)}
    assert {"agent_started", "email_sent"}.issubset(audit_actions)
    evals = service.store.list_evals(limit=20)
    assert evals
    assert any(item["name"] == "email_integrity" and item["passed"] for item in evals)

    snapshot = service.status_snapshot()
    assert snapshot["goal"]["statement"]
    assert len(snapshot["goal"]["metrics"]) == 5
    assert snapshot["counts"]["traces"] >= 4
    assert snapshot["schedule"]["alerts_poll_minutes"] == 15


def test_kill_switch_blocks_jobs_and_resume_releases_it(tmp_path) -> None:
    entry = make_entry("alpha", "Alpha Blog", "Blocked article", "https://alpha.example/blog/blocked")
    fetcher = FakeFetcher({"alpha": [entry]})
    service, _ = build_service(tmp_path, fetcher, RecordingLLM(), baseline_on_first_poll=False)
    service.pause(surface="cli")
    blocked_poll = service.poll_alerts(surface="cli")
    blocked_digest = service.run_digest(force=True, surface="cli")
    blocked_dream = service.run_dreaming(surface="cli")
    assert blocked_poll.status == "skipped"
    assert blocked_poll.stats["reason"] == "kill_switch"
    assert blocked_digest.status == "skipped"
    assert blocked_dream.status == "skipped"
    assert service.store.count_emails() == 0

    actions = [row["action"] for row in service.store.list_audit_events(limit=30)]
    assert "kill_switch" in actions
    assert "job_blocked" in actions

    service.resume(surface="cli")
    allowed = service.poll_alerts(surface="cli")
    assert allowed.status == "ok"
    assert allowed.stats["emails"] == 1


def test_schedule_updates_persist_and_are_audited(tmp_path) -> None:
    service, settings = build_service(tmp_path, FakeFetcher({"alpha": []}), RecordingLLM())
    schedule = service.update_schedule(
        alerts_poll_minutes=45,
        heartbeat_minutes=10,
        digest_time="22:30",
        dream_time="04:15",
        reason="reader prefers a slower cadence",
        surface="cli",
    )
    assert schedule == {
        "alerts_poll_minutes": 45,
        "heartbeat_minutes": 10,
        "digest_time": "22:30",
        "dream_time": "04:15",
    }
    assert service.store.get_state("schedule.alerts_poll_minutes") == "45"
    audit = service.store.list_audit_events(limit=20)
    assert any(row["action"] == "schedule_update" and "slower cadence" in (row["detail"] or "") for row in audit)
    try:
        service.update_schedule(alerts_poll_minutes=0)
    except ValueError as exc:
        assert "between 1 and 1440" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_dreaming_compacts_memory_and_writes_auditable_files(tmp_path) -> None:
    entry = make_entry("alpha", "Alpha Blog", "Feedback article", "https://alpha.example/blog/feedback")
    fetcher = FakeFetcher({"alpha": [entry]})
    service, settings = build_service(tmp_path, fetcher, RecordingLLM(), baseline_on_first_poll=False)
    service.poll_alerts()
    email = service.store.get_email_by_token(service.store.list_emails()[0]["token"])
    service.record_feedback(
        email_id=email["id"],
        token=email["token"],
        tags=["too_long"],
        note="Keep the summary tight.",
        items=[("https://alpha.example/blog/feedback", "Feedback article", "more")],
        surface="web",
    )
    result = service.run_dreaming(surface="cli")
    assert result.status == "ok"
    memory_dir = settings.memory_dir
    assert (memory_dir / "profile.md").exists()
    assert (memory_dir / "discoveries.md").exists()
    assert (memory_dir / "dream-log.md").exists()
    discoveries = (memory_dir / "discoveries.md").read_text(encoding="utf-8")
    assert "feedback slip" in discoveries
    profile = (memory_dir / "profile.md").read_text(encoding="utf-8")
    assert "Keep the summary tight." in profile
    assert "shorter and denser" in profile
    trace_kinds = {row["kind"] for row in service.store.list_traces(limit=50)}
    assert {"feedback", "dream", "eval"}.issubset(trace_kinds)
    assert any(row["action"] == "dream" for row in service.store.list_audit_events(limit=40))
    goals = service.status_snapshot()["goal"]["metrics"]
    feedback_capture = next(item for item in goals if item["id"] == "feedback_capture")
    assert feedback_capture["state"] == "ok"
    assert service.store.get_state("last_dream_date") is not None


def test_heartbeat_is_recorded_and_quiet_when_healthy(tmp_path) -> None:
    service, settings = build_service(tmp_path, FakeFetcher({"alpha": []}), RecordingLLM())
    result = service.run_heartbeat(surface="cli")
    assert result.status == "ok"
    assert result.stats["attention"] == []
    assert (settings.memory_dir / "heartbeat.md").exists()
    checklist = (settings.memory_dir / "heartbeat.md").read_text(encoding="utf-8")
    assert "Quiet: nothing needs attention." in checklist
    assert any(row["kind"] == "heartbeat" for row in service.store.list_traces(limit=20))
    assert service.store.get_state("last_heartbeat_at") is not None
    service.pause()
    paused = service.run_heartbeat(surface="cli")
    assert paused.status == "skipped"


def test_llm_budget_guardrail_blocks_calls_outside_prompt(tmp_path) -> None:
    settings = make_settings(tmp_path, llm_provider="mock")
    policy = Policy(PolicyConfig(max_llm_calls_per_hour=1, max_retries_per_article=2))
    service = NeuralNotesService(
        settings,
        fetcher=FakeFetcher({"alpha": [], "beta": []}),
        llm=RecordingLLM(),
        sources=simple_sources(),
        policy=policy,
    )
    content = service._generate(
        task_name="first",
        system="system",
        user="user",
        model="mock",
        task_key="budget:1",
        run_id=None,
        surface="test",
    )
    assert content
    try:
        service._generate(
            task_name="second",
            system="system",
            user="user",
            model="mock",
            task_key="budget:2",
            run_id=None,
            surface="test",
        )
    except PolicyBlockedError as exc:
        assert "budget" in str(exc)
    else:
        raise AssertionError("expected PolicyBlockedError")
    assert any(
        row["action"] == "llm_budget" and row["outcome"] == "blocked"
        for row in service.store.list_audit_events(limit=20)
    )


def test_interrupted_run_is_recovered_on_startup(tmp_path) -> None:
    service, settings = build_service(tmp_path, FakeFetcher({"alpha": []}), RecordingLLM())
    run_id = service.store.start_run("alerts", "2026-12-15")
    service.close()
    restarted = NeuralNotesService(
        settings,
        fetcher=FakeFetcher({"alpha": []}),
        llm=RecordingLLM(),
        sources=simple_sources(),
    )
    runs = restarted.store.list_runs(limit=10)
    recovered = next(run for run in runs if run["id"] == run_id)
    assert recovered["status"] == "interrupted"
    assert any("recovered 1 interrupted run" in (row["detail"] or "") for row in restarted.store.list_audit_events(limit=20))
