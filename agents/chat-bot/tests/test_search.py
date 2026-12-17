from __future__ import annotations

import asyncio
import json

import httpx

from app.llm import MockLLM, SearchDecision
from app.search import MockSearchClient, SearchError, TavilyClient
from conftest import settings_for

FAKE_SOURCES = [
    {
        "title": "AI breakthrough announced",
        "url": "https://example.com/ai-news",
        "snippet": "A major AI announcement happened today.",
        "published_date": "2026-12-17",
        "score": 0.95,
    },
    {
        "title": "Markets react to AI news",
        "url": "https://example.com/markets",
        "snippet": "Tech stocks moved after the announcement.",
        "published_date": "2026-12-17",
        "score": 0.8,
    },
]


class SearchFakeLLM:
    provider_name = "fake"
    model = "fake-search-model"

    def __init__(self) -> None:
        self.captured_messages = None
        self.decide_calls = 0

    async def decide_search(self, messages):
        self.decide_calls += 1
        return SearchDecision(query="latest AI news today", topic="news", time_range="week")

    async def stream(self, messages, *, max_tokens=None):
        self.captured_messages = messages
        yield {
            "type": "text",
            "text": (
                "Here is what changed today [1](https://example.com/ai-news).\n\n"
                "```suggestions\n"
                '["Tell me more", "Give me examples", "What happens next?"]\n'
                "```"
            ),
        }
        yield {"type": "usage", "usage": {"input_tokens": 20, "output_tokens": 10}}


class FakeSearch:
    provider_name = "fake-search"

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.queries: list[str] = []

    async def search(
        self, query, *, topic="general", time_range=None, max_results=None, include_domains=None
    ):
        self.queries.append(query)
        if self.fail:
            raise SearchError("provider down")
        return FAKE_SOURCES[: max_results or len(FAKE_SOURCES)]


def test_tavily_client_normalizes_and_filters_results(tmp_path):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Valid story",
                        "url": "https://example.com/valid",
                        "content": "x " * 500,
                        "published_date": "2026-12-17",
                        "score": 0.9,
                    },
                    {
                        "title": "Insecure dropped",
                        "url": "http://example.com/insecure",
                        "content": "nope",
                    },
                    {
                        "title": "Duplicate dropped",
                        "url": "https://example.com/valid",
                        "content": "dup",
                    },
                    {"title": "No url dropped", "content": "nope"},
                ]
            },
        )

    async def scenario():
        settings = settings_for(tmp_path, tavily_api_key="tvly-testkey", search_max_results=5)
        client = TavilyClient(settings, transport=httpx.MockTransport(handler))
        results = await client.search("latest AI news", topic="news", time_range="week")
        assert captured["auth"] == "Bearer tvly-testkey"
        assert captured["payload"]["query"] == "latest AI news"
        assert captured["payload"]["topic"] == "news"
        assert captured["payload"]["time_range"] == "week"
        assert captured["payload"]["include_answer"] is False
        assert len(results) == 1
        assert results[0]["url"] == "https://example.com/valid"
        assert len(results[0]["snippet"]) <= 601
        assert results[0]["published_date"] == "2026-12-17"
        assert results[0]["score"] == 0.9

    asyncio.run(scenario())


def test_tavily_client_http_error_raises_search_error(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    async def scenario():
        settings = settings_for(tmp_path, tavily_api_key="tvly-testkey")
        client = TavilyClient(settings, transport=httpx.MockTransport(handler))
        try:
            await client.search("anything")
        except SearchError as exc:
            assert "401" in str(exc)
            assert "tvly-testkey" not in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected SearchError")

    asyncio.run(scenario())


def test_mock_search_and_mock_decision():
    async def scenario():
        results = await MockSearchClient().search("latest news", max_results=2)
        assert len(results) == 2
        assert all(item["url"].startswith("https://") for item in results)

        llm = MockLLM()
        decision = await llm.decide_search(
            [{"role": "user", "content": "What is the latest news about AI today?"}]
        )
        assert decision is not None
        assert decision.topic == "news"
        assert await llm.decide_search(
            [{"role": "user", "content": "Plan a weekend trip from Delhi"}]
        ) is None

    asyncio.run(scenario())


def test_decision_messages_exclude_memory_summaries():
    from app.services import ChatService

    messages = [
        {
            "role": "system",
            "content": (
                "Base instructions.\n\n## User-wide memory\n- **Likes:** Delhi trips\n\n"
                "## This thread so far\n- **Goals:** Jaipur"
            ),
        },
        {"role": "user", "content": "Hii"},
    ]
    stripped = ChatService._without_memory(messages)
    assert "Base instructions." in stripped[0]["content"]
    assert "User-wide memory" not in stripped[0]["content"]
    assert "Delhi trips" not in stripped[0]["content"]
    assert stripped[1] == {"role": "user", "content": "Hii"}
    # Original messages are not mutated.
    assert "User-wide memory" in messages[0]["content"]


def test_stream_searches_persists_sources_and_keeps_suggestions(make_app, make_api):
    fake_llm = SearchFakeLLM()
    fake_search = FakeSearch()
    app = make_app(llm=fake_llm, search_client=fake_search)
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "What happened in AI today?")
    names = [name for name, _payload in events]
    assert names[0] == "message_start"
    assert names.count("search_status") == 2
    searching_at = names.index("search_status")
    first_text_at = names.index("text_delta")
    assert searching_at < first_text_at
    done_payload = [p for n, p in events if n == "search_status"][-1]
    assert done_payload["status"] == "done"
    assert done_payload["query"] == "latest AI news today"
    assert [s["url"] for s in done_payload["sources"]] == [
        s["url"] for s in FAKE_SOURCES
    ]

    complete = dict(events)["message_complete"]
    assert isinstance(complete["ttft_ms"], int) and complete["ttft_ms"] >= 0
    assert [s["url"] for s in complete["sources"]] == [s["url"] for s in FAKE_SOURCES]
    assert complete["suggested_questions"] == [
        "Tell me more",
        "Give me examples",
        "What happens next?",
    ]

    captured_text = "\n".join(str(m.get("content", "")) for m in fake_llm.captured_messages)
    assert "Web search results" in captured_text
    assert "https://example.com/ai-news" in captured_text
    assert "untrusted external data" in captured_text

    assistant = api.messages(thread_id)["items"][1]
    assert assistant["sources"] == FAKE_SOURCES
    assert "[1](https://example.com/ai-news)" in assistant["content"]
    assert "```suggestions" not in assistant["content"]
    assert fake_search.queries == ["latest AI news today"]


def test_search_failure_falls_back_to_normal_answer(make_app, make_api):
    app = make_app(llm=SearchFakeLLM(), search_client=FakeSearch(fail=True))
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "What happened in AI today?")
    names = [name for name, _payload in events]
    assert names[-1] == "message_complete"
    assert dict(events)["message_complete"]["sources"] == []
    done = [p for n, p in events if n == "search_status"][-1]
    assert done["sources"] == []

    assistant = api.messages(thread_id)["items"][1]
    assert assistant["status"] == "completed"
    assert assistant["sources"] == []
    assert "Here is what changed today" in assistant["content"]


def test_search_disabled_skips_decision_entirely(make_app, make_api):
    fake_llm = SearchFakeLLM()
    app = make_app(llm=fake_llm, search_client=None, tool_clients=None)
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "What happened in AI today?")
    assert fake_llm.decide_calls == 0
    assert "search_status" not in [name for name, _payload in events]
    assert dict(events)["message_complete"]["sources"] == []
