from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.llm import LLMError
from app.utils import utc_now


class InvalidA2UILLM:
    provider_name = "fake"
    model = "fake-invalid-a2ui"

    async def stream(self, messages, *, max_tokens=None):
        yield {
            "type": "text",
            "text": "Hello there.\n\n```a2ui\n"
            '[{"version":"1.0","updateComponents":{"surfaceId":"x","components":[{"id":"root","component":"Script","text":"alert(1)"}]}}]\n```',
        }
        yield {"type": "usage", "usage": {"input_tokens": 12, "output_tokens": 9}}


class InvalidSuggestionsLLM:
    provider_name = "fake"
    model = "fake-invalid-suggestions"

    async def stream(self, messages, *, max_tokens=None):
        """Yield a reply whose suggestions block is malformed JSON."""
        yield {
            "type": "text",
            "text": "Here is the answer.\n\n```suggestions\nnot json at all\n```",
        }
        yield {"type": "usage", "usage": {"input_tokens": 4, "output_tokens": 6}}


class PartialFailureLLM:
    provider_name = "fake"
    model = "fake-partial"

    async def stream(self, messages, *, max_tokens=None):
        yield {"type": "text", "text": "Partial answer before failure"}
        raise LLMError("upstream secret stack detail should stay server-side")


def test_trip_prompt_streams_text_and_a2ui_and_persists(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread = api.create_thread()
    thread_id = thread["thread_id"]
    request_id = f"req-{uuid.uuid4().hex}"

    events, status_code, headers = api.stream_events(
        thread_id,
        "Plan a weekend trip from Delhi. I like nature, adventure and good food.",
        request_id=request_id,
    )
    assert status_code == 200
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"].startswith("no-cache")

    names = [event for event, _payload in events]
    assert names[0] == "message_start"
    assert names[-1] == "message_complete"
    assert "text_delta" in names
    assert names.count("a2ui_message") == 3
    assert "error" not in names

    start = events[0][1]
    assert start["request_id"] == request_id
    assert start["thread_id"] == thread_id
    assert start["message_id"].startswith("msg_")

    a2ui_payloads = [payload for name, payload in events if name == "a2ui_message"]
    assert all(payload["protocol_version"] == "1.0" for payload in a2ui_payloads)
    assert "createSurface" in a2ui_payloads[0]["payload"]
    assert "updateComponents" in a2ui_payloads[1]["payload"]
    assert "updateDataModel" in a2ui_payloads[2]["payload"]

    complete = events[-1][1]
    assert complete["message_id"] == start["message_id"]
    assert complete["usage"]["input_tokens"] > 0
    assert complete["usage"]["output_tokens"] > 0
    assert complete["summary_due"] is False
    assert complete["sources"] == []
    assert isinstance(complete["ttft_ms"], int) and complete["ttft_ms"] >= 0
    assert "search_status" not in names
    assert complete["suggested_questions"] == [
        "Show the 2-day itinerary for Rishikesh",
        "Compare the three destinations",
        "Plan a budget-friendly version under ₹10,000",
    ]
    streamed_text = "".join(
        str(payload["delta"]) for name, payload in events if name == "text_delta"
    )
    assert "```suggestions" not in streamed_text
    assert "Show the 2-day itinerary for Rishikesh" not in streamed_text

    messages = api.messages(thread_id)["items"]
    assert len(messages) == 2
    user_message, assistant = messages
    assert user_message["role"] == "user" and user_message["status"] == "completed"
    assert assistant["role"] == "assistant" and assistant["status"] == "completed"
    assert assistant["model"] == "mock-gpt-oss-120b"
    assert "weekend trip plan from Delhi" in assistant["content"]
    assert "```a2ui" not in assistant["content"]
    assert "```suggestions" not in assistant["content"]
    assert assistant["suggested_questions"] == [
        "Show the 2-day itinerary for Rishikesh",
        "Compare the three destinations",
        "Plan a budget-friendly version under ₹10,000",
    ]
    assert isinstance(assistant["ttft_ms"], int) and assistant["ttft_ms"] >= 0
    part_types = [part["type"] for part in assistant["parts"]]
    assert part_types[0] == "text"
    assert part_types.count("a2ui") == 3
    assert assistant["completed_at"] is not None


def test_duplicate_request_id_replays_without_new_messages(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]
    request_id = f"req-{uuid.uuid4().hex}"

    first = api.send_message(thread_id, "Explain MongoDB indexes", request_id=request_id)
    first_start = first[0][1]
    first_complete = first[-1][1]
    assert first[0][0] == "message_start"
    assert first[-1][0] == "message_complete"

    second = api.send_message(thread_id, "Explain MongoDB indexes", request_id=request_id)
    assert second[0][0] == "message_start"
    assert second[0][1]["replayed"] is True
    assert second[0][1]["message_id"] == first_start["message_id"]
    assert second[-1][0] == "message_complete"
    assert second[-1][1]["message_id"] == first_complete["message_id"]

    messages = api.messages(thread_id)["items"]
    assert len(messages) == 2

    # A different request_id creates a new turn normally.
    api.send_message(thread_id, "Explain MongoDB indexes once more")
    assert len(api.messages(thread_id)["items"]) == 4


def test_invalid_a2ui_payload_is_rejected_with_safe_fallback(make_app, make_api):
    app = make_app(llm=InvalidA2UILLM())
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "Show me a card")
    names = [name for name, _payload in events]
    assert "a2ui_message" not in names
    assert names[-1] == "message_complete"
    deltas = "".join(
        str(payload["delta"]) for name, payload in events if name == "text_delta"
    )
    assert "Hello there." in deltas
    assert "The interactive card could not be displayed." in deltas
    assert "alert(1)" not in deltas

    assistant = api.messages(thread_id)["items"][1]
    assert assistant["status"] == "completed"
    assert "The interactive card could not be displayed." in assistant["content"]
    assert all(part["type"] == "text" for part in assistant["parts"])


def test_invalid_suggestions_block_is_stripped_without_fallback(make_app, make_api):
    app = make_app(llm=InvalidSuggestionsLLM())
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "Tell me something")
    assert events[-1][0] == "message_complete"
    assert events[-1][1]["suggested_questions"] == []
    streamed_text = "".join(
        str(payload["delta"]) for name, payload in events if name == "text_delta"
    )
    assert "not json at all" not in streamed_text
    assert "could not be displayed" not in streamed_text

    assistant = api.messages(thread_id)["items"][1]
    assert assistant["status"] == "completed"
    assert assistant["suggested_questions"] == []
    assert "not json at all" not in assistant["content"]


def test_upstream_error_streams_error_event_and_persists_partial(make_app, make_api):
    app = make_app(llm=PartialFailureLLM())
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "Tell me something")
    names = [name for name, _payload in events]
    assert names[0] == "message_start"
    assert "error" in names
    assert "message_complete" not in names
    error_payload = dict(events)["error"]
    assert error_payload["code"] == "UPSTREAM_ERROR"
    assert "upstream secret stack detail" not in error_payload["message"]

    messages = api.messages(thread_id)["items"]
    assistant = messages[1]
    assert assistant["status"] == "failed"
    assert assistant["error_code"] == "UPSTREAM_ERROR"
    assert assistant["content"] == "Partial answer before failure"
    assert assistant["completed_at"] is not None
    assert isinstance(assistant["ttft_ms"], int) and assistant["ttft_ms"] >= 0


def test_active_generation_and_message_validation(make_app, make_api):
    app = make_app()
    api = make_api(app)
    auth = api.signup()
    thread = api.create_thread()
    thread_id = thread["thread_id"]

    # Validation errors happen before any generation starts.
    empty = api.post(
        f"/api/threads/{thread_id}/messages/stream",
        json_body={"content": "   ", "request_id": "req-empty-1234"},
    )
    assert empty.status_code == 422
    too_long = api.post(
        f"/api/threads/{thread_id}/messages/stream",
        json_body={"content": "x" * 50001, "request_id": "req-long-1234"},
    )
    assert too_long.status_code == 422
    no_csrf, status_code, _headers = api.stream_events(
        thread_id, "Hello", headers={"X-CSRF-Token": "wrong"}
    )
    assert status_code == 403 and no_csrf == []

    # Seed a streaming assistant message to simulate an in-flight generation.
    now = utc_now()
    app.state.store._messages["msg_inflight"] = {  # noqa: SLF001
        "message_id": "msg_inflight",
        "user_id": auth["user"]["user_id"],
        "thread_id": thread_id,
        "role": "assistant",
        "content": "",
        "parts": [],
        "status": "streaming",
        "model": "mock",
        "usage": None,
        "request_id": "req-inflight",
        "created_at": now,
        "completed_at": None,
    }
    events, status_code, _ = api.stream_events(thread_id, "Another message")
    assert status_code == 409 and events == []

    # Startup stale-generation cleanup marks abandoned streams as failed.
    app.state.store._messages["msg_inflight"]["status"] = "streaming"  # noqa: SLF001
    import asyncio

    changed = asyncio.run(app.state.store.fail_stale_generations(now + timedelta(seconds=5)))
    assert changed == 1
    assert app.state.store._messages["msg_inflight"]["status"] == "failed"  # noqa: SLF001


def test_message_length_limit_from_settings(tmp_path, make_app, make_api):
    from conftest import settings_for

    app = make_app(settings=settings_for(tmp_path, max_message_chars=100))
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]
    response = api.post(
        f"/api/threads/{thread_id}/messages/stream",
        json_body={"content": "x" * 101, "request_id": "req-too-long-1234"},
    )
    assert response.status_code == 422
    assert "too long" in response.json()["detail"]
    events, status_code, _headers = api.stream_events(thread_id, "x" * 101)
    assert status_code == 422 and events == []
