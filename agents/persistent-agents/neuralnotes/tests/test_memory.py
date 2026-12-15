from __future__ import annotations

from app.db import Store
from app.memory import Memory


def test_memory_starts_with_default_and_learns_from_feedback(tmp_path) -> None:
    store = Store(tmp_path / "desk.db")
    memory = Memory(store, memory_dir=tmp_path / "memory")
    context = memory.context()
    assert "No explicit style feedback yet" in context
    assert (tmp_path / "memory" / "profile.md").exists()

    email_id = store.create_email(
        token="tok-1",
        kind="alert",
        subject="Test alert",
        recipient="inbox@localhost",
        html_body="<p>x</p>",
        text_body="x",
        article_urls=["https://example.com/a"],
        article_meta=[{"url": "https://example.com/a", "title": "Agents in production", "source": "Example"}],
        artifact_path=None,
        status="dry_run",
    )
    store.add_feedback(
        email_id=email_id,
        token="tok-1",
        tags=["too_long", "too_hypey"],
        note="Lead with numbers and skip the funding news.",
        items=[("https://example.com/a", "Agents in production", "more")],
    )
    snapshot = memory.refresh()
    assert any("shorter and denser" in item for item in snapshot["directives"])
    assert any("neutral, evidence-led" in item for item in snapshot["directives"])
    assert snapshot["liked_articles"] == ["Agents in production"]
    context = memory.context()
    assert "Lead with numbers and skip the funding news." in context
    assert "Agents in production" in context
    assert "shorter and denser" in context
    profile = (tmp_path / "memory" / "profile.md").read_text(encoding="utf-8")
    assert "shorter and denser" in profile
    memory.set_discoveries(["One article failed after retries."])
    assert "One article failed" in memory.context()
    assert (tmp_path / "memory" / "discoveries.md").exists()
