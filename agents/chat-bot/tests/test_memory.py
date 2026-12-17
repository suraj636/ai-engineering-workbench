from __future__ import annotations

import asyncio
from datetime import timedelta

from app.config import Settings
from app.llm import LLMError, MockLLM, estimate_messages_tokens
from app.memory import SummaryService, build_context_messages
from app.store import MemoryStore
from app.utils import utc_now


def make_settings(**overrides) -> Settings:
    defaults = {
        "app_env": "test",
        "store_backend": "memory",
        "llm_provider": "mock",
        "rate_limit_enabled": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


async def seed_user(store: MemoryStore, user_id: str, email: str) -> None:
    now = utc_now()
    await store.create_user(
        {
            "user_id": user_id,
            "email": email,
            "name": "Test User",
            "password_hash": "irrelevant",
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }
    )


async def seed_thread(
    store: MemoryStore,
    user_id: str,
    thread_id: str,
    *,
    title: str = "Thread",
    updated_at=None,
    summary: str = "",
    summary_version: int = 0,
    status: str = "active",
) -> dict:
    now = updated_at or utc_now()
    thread = {
        "thread_id": thread_id,
        "user_id": user_id,
        "title": title,
        "summary": summary,
        "summary_version": summary_version,
        "summary_updated_at": None,
        "summarized_message_count": 0,
        "status": status,
        "created_at": now,
        "updated_at": now,
    }
    await store.create_thread(thread)
    return thread


async def add_completed_message(
    store: MemoryStore,
    user_id: str,
    thread_id: str,
    message_id: str,
    role: str,
    content: str,
    created_at,
) -> None:
    await store.create_message(
        {
            "message_id": message_id,
            "user_id": user_id,
            "thread_id": thread_id,
            "role": role,
            "content": content,
            "parts": [{"type": "text", "payload": {"text": content}}],
            "status": "completed",
            "model": "mock" if role == "assistant" else None,
            "usage": None,
            "request_id": f"req-{message_id}",
            "created_at": created_at,
            "completed_at": created_at,
        }
    )


def test_thread_summary_threshold_versioning_and_global_summary():
    async def scenario():
        settings = make_settings(summary_message_threshold=2)
        store = MemoryStore()
        service = SummaryService(settings, store, MockLLM())
        now = utc_now()
        await seed_user(store, "usr_1", "one@example.com")
        await seed_thread(store, "usr_1", "th_1")

        await add_completed_message(
            store, "usr_1", "th_1", "msg_1", "user", "I want to plan a quiet weekend trip.", now
        )
        await add_completed_message(
            store,
            "usr_1",
            "th_1",
            "msg_2",
            "assistant",
            "Here are three calm options to consider.",
            now + timedelta(seconds=1),
        )

        assert await service.maybe_refresh_thread_summary("th_1", "usr_1") is True
        thread = await store.get_thread("th_1", "usr_1")
        assert thread is not None
        assert thread["summary"]
        assert all(
            line.startswith("- **") for line in thread["summary"].splitlines()
        )
        assert "**Likes / preferences:**" in thread["summary"]
        assert "calm trips" in thread["summary"]
        assert "**Goals / tasks:**" in thread["summary"]
        assert thread["summary_version"] == 1
        assert thread["summarized_message_count"] == 2
        assert thread["summary_updated_at"] is not None

        # Nothing new since the last summary: no refresh, no version bump.
        assert await service.maybe_refresh_thread_summary("th_1", "usr_1") is False
        assert (await store.get_thread("th_1", "usr_1"))["summary_version"] == 1

        first_memory = await store.get_user_memory("usr_1")
        assert first_memory is not None
        assert first_memory["included_thread_ids"] == ["th_1"]
        assert first_memory["global_summary"]
        assert first_memory["global_summary"].startswith("- **")
        assert "calm trips" in first_memory["global_summary"]
        assert first_memory["updated_at"] is not None

        await add_completed_message(
            store,
            "usr_1",
            "th_1",
            "msg_3",
            "user",
            "Make it kid friendly and close to Delhi.",
            now + timedelta(seconds=2),
        )
        await add_completed_message(
            store,
            "usr_1",
            "th_1",
            "msg_4",
            "assistant",
            "Mussoorie is an easy drive and has gentle walks.",
            now + timedelta(seconds=3),
        )
        assert await service.maybe_refresh_thread_summary("th_1", "usr_1") is True
        thread = await store.get_thread("th_1", "usr_1")
        assert thread["summary_version"] == 2
        assert thread["summarized_message_count"] == 4
        second_memory = await store.get_user_memory("usr_1")
        assert second_memory["summary_version"] > first_memory["summary_version"]
        assert second_memory["included_thread_ids"] == ["th_1"]
        assert "summary_version" in second_memory

    asyncio.run(scenario())


def test_global_summary_uses_latest_ten_active_thread_summaries():
    async def scenario():
        settings = make_settings(global_summary_max_threads=10)
        store = MemoryStore()
        service = SummaryService(settings, store, MockLLM())
        base = utc_now() - timedelta(hours=3)
        await seed_user(store, "usr_1", "one@example.com")
        thread_ids = []
        for index in range(12):
            thread_id = f"th_{index:02d}"
            thread_ids.append(thread_id)
            await seed_thread(
                store,
                "usr_1",
                thread_id,
                title=f"Topic {index}",
                summary=f"Summary for thread {index}.",
                summary_version=1,
                updated_at=base + timedelta(minutes=index),
            )
        # An archived thread and another user's newer thread must be excluded.
        await seed_thread(
            store,
            "usr_1",
            "th_archived",
            summary="Archived summary",
            summary_version=1,
            updated_at=base + timedelta(hours=2),
            status="archived",
        )
        await seed_user(store, "usr_2", "two@example.com")
        await seed_thread(
            store,
            "usr_2",
            "th_other",
            summary="Other user's summary",
            summary_version=1,
            updated_at=base + timedelta(hours=3),
        )

        assert await service.refresh_global_summary("usr_1") is True
        memory = await store.get_user_memory("usr_1")
        expected = list(reversed(thread_ids))[:10]
        assert memory["included_thread_ids"] == expected
        assert len(memory["included_thread_ids"]) == 10
        assert "th_00" not in memory["included_thread_ids"]
        assert "th_01" not in memory["included_thread_ids"]
        assert "th_archived" not in memory["included_thread_ids"]
        assert "th_other" not in memory["included_thread_ids"]
        assert memory["summary_version"] == 1
        assert memory["updated_at"] is not None
        assert memory["global_summary"]

        # Archiving the newest thread and refreshing records the new window/version.
        await store.archive_thread("th_11", "usr_1", utc_now())
        assert await service.refresh_global_summary("usr_1") is True
        updated = await store.get_user_memory("usr_1")
        assert updated["summary_version"] == 2
        assert updated["included_thread_ids"] == list(reversed(thread_ids))[1:11]
        assert "th_11" not in updated["included_thread_ids"]

    asyncio.run(scenario())


class FailingLLM:
    provider_name = "failing"
    model = "failing-model"

    async def stream(self, messages, *, max_tokens=None):
        raise LLMError("summary generation failed")
        yield {}  # pragma: no cover - makes this an async generator


def test_summary_failure_keeps_previous_valid_summary():
    async def scenario():
        settings = make_settings(summary_message_threshold=2, global_summary_max_threads=10)
        store = MemoryStore()
        service = SummaryService(settings, store, FailingLLM())
        now = utc_now()
        await seed_user(store, "usr_1", "one@example.com")
        thread = await seed_thread(
            store,
            "usr_1",
            "th_1",
            summary="Previous valid summary",
            summary_version=3,
        )
        await store.update_thread(
            "th_1",
            "usr_1",
            {"summary_updated_at": now - timedelta(hours=1), "summarized_message_count": 0},
        )
        await add_completed_message(store, "usr_1", "th_1", "msg_1", "user", "Hello", now)
        await add_completed_message(
            store, "usr_1", "th_1", "msg_2", "assistant", "Hi there", now + timedelta(seconds=1)
        )
        assert await service.maybe_refresh_thread_summary("th_1", "usr_1") is False
        current = await store.get_thread("th_1", "usr_1")
        assert current["summary"] == "Previous valid summary"
        assert current["summary_version"] == 3
        assert current["summary_updated_at"] == now - timedelta(hours=1)

        await store.save_user_memory(
            "usr_1",
            {
                "global_summary": "Existing global summary",
                "included_thread_ids": ["th_old"],
                "summary_version": 5,
                "updated_at": now - timedelta(hours=2),
            },
            expected_version=None,
        )
        assert await service.refresh_global_summary("usr_1") is False
        memory = await store.get_user_memory("usr_1")
        assert memory["global_summary"] == "Existing global summary"
        assert memory["included_thread_ids"] == ["th_old"]
        assert memory["summary_version"] == 5
        assert thread["status"] == "active"

    asyncio.run(scenario())


class ConcurrentBumpLLM:
    """Updates the thread while the summary model call is in flight."""

    provider_name = "concurrent"
    model = "concurrent-model"

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    async def stream(self, messages, *, max_tokens=None):
        await self.store.update_thread(
            "th_1",
            "usr_1",
            {"summary": "Newer summary", "summary_version": 5},
        )
        yield {"type": "text", "text": "Summary generated from stale snapshot"}
        yield {"type": "usage", "usage": {"input_tokens": 5, "output_tokens": 5}}


def test_summary_version_conflict_does_not_overwrite_newer_state():
    async def scenario():
        settings = make_settings(summary_message_threshold=2)
        store = MemoryStore()
        now = utc_now()
        await seed_user(store, "usr_1", "one@example.com")
        await seed_thread(store, "usr_1", "th_1", summary="Old", summary_version=4)
        await add_completed_message(store, "usr_1", "th_1", "msg_1", "user", "Hi", now)
        await add_completed_message(store, "usr_1", "th_1", "msg_2", "assistant", "Hello", now)

        service = SummaryService(settings, store, ConcurrentBumpLLM(store))
        assert await service.refresh_thread_summary("th_1", "usr_1") is False
        thread = await store.get_thread("th_1", "usr_1")
        assert thread["summary"] == "Newer summary"
        assert thread["summary_version"] == 5

    asyncio.run(scenario())


def test_context_assembly_includes_memories_bounded_history_and_current_turn():
    settings = make_settings(
        context_token_budget=1500,
        recent_message_limit=4,
        max_message_chars=8000,
    )
    history = []
    for index in range(10):
        history.append(
            {
                "role": "user" if index % 2 == 0 else "assistant",
                "content": f"History message {index}: " + ("detail " * 28),
                "parts": [
                    {
                        "type": "text",
                        "payload": {"text": f"History message {index}: " + ("detail " * 28)},
                    }
                ],
            }
        )
    messages = build_context_messages(
        settings,
        global_summary="User likes calm weekend trips near Delhi.",
        thread_summary="They narrowed the choice to Mussoorie.",
        history=history,
        current_user_text="What should I pack?",
    )
    system = messages[0]
    assert system["role"] == "system"
    assert "User likes calm weekend trips near Delhi." in system["content"]
    assert "They narrowed the choice to Mussoorie." in system["content"]
    assert "background reference about the user only" in system["content"]
    assert "Never infer the current request from memory" in system["content"]
    assert "A2UI v1.0" in system["content"]
    assert messages[-1] == {"role": "user", "content": "What should I pack?"}
    history_messages = messages[1:-1]
    assert 1 <= len(history_messages) <= 4
    assert history_messages[-1]["content"].startswith("History message 9:")
    assert all("History message 0:" not in item["content"] for item in history_messages)
    assert estimate_messages_tokens(messages) <= settings.context_token_budget + 40
    # The current turn is always included, even if history is trimmed.
    assert messages[-1]["content"] == "What should I pack?"


def test_streaming_message_triggers_thread_and_global_summary(tmp_path, make_app, make_api):
    from conftest import settings_for

    app = make_app(settings=settings_for(tmp_path, summary_message_threshold=2))
    api = make_api(app)
    auth = api.signup()
    user_id = auth["user"]["user_id"]
    thread_id = api.create_thread()["thread_id"]
    events = api.send_message(thread_id, "Plan a quiet weekend trip from Delhi")
    complete = dict(events)["message_complete"]
    assert complete["summary_due"] is True

    thread = api.client.get(f"/api/threads/{thread_id}").json()
    assert thread["summary"]
    assert thread["summary_version"] == 1
    assert thread["summary_updated_at"] is not None

    import asyncio

    memory = asyncio.run(app.state.store.get_user_memory(user_id))
    assert memory is not None
    assert memory["included_thread_ids"] == [thread_id]
    assert memory["global_summary"]


def test_context_assembly_without_memories_or_history():
    settings = make_settings(context_token_budget=2000)
    messages = build_context_messages(
        settings,
        global_summary="",
        thread_summary="",
        history=[],
        current_user_text="Hello",
    )
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert "User-wide memory" not in messages[0]["content"]
    assert "This thread so far" not in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "Hello"}


def test_trivial_greeting_excludes_all_memory():
    settings = make_settings(context_token_budget=2000)
    for greeting in ("Hii", "hello!", "Hi there", "Thanks so much"):
        messages = build_context_messages(
            settings,
            global_summary="- **Likes / preferences:** weekend trips from Delhi",
            thread_summary="- **Goals / tasks:** plan a Jaipur itinerary",
            history=[],
            current_user_text=greeting,
        )
        system = messages[0]["content"]
        assert "User-wide memory" not in system, greeting
        assert "This thread so far" not in system, greeting
        assert "weekend trips" not in system, greeting
        assert messages[-1] == {"role": "user", "content": greeting}


def test_substantive_turn_still_gets_memory_with_guard():
    settings = make_settings(context_token_budget=2000)
    messages = build_context_messages(
        settings,
        global_summary="- **Likes / preferences:** weekend trips from Delhi",
        thread_summary="",
        history=[],
        current_user_text="What is the weather in Delhi today?",
    )
    system = messages[0]["content"]
    assert "User-wide memory" in system
    assert "background reference about the user only" in system
