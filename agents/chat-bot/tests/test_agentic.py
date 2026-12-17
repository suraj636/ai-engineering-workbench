from __future__ import annotations

import asyncio
import uuid

from app.llm import SearchDecision
from app.tools import CalculatorTool, ToolClients


class MultiStepFakeLLM:
    provider_name = "fake"
    model = "fake-agentic"

    def __init__(self) -> None:
        self.decide_calls = 0
        self.captured_messages = None

    async def decide_search(self, messages):
        self.decide_calls += 1
        if self.decide_calls == 1:
            return SearchDecision(query="latest AI news today", topic="news")
        if self.decide_calls == 2:
            return SearchDecision(
                query="https://example.com/ai-news",
                tool="fetch_url",
                arguments={"url": "https://example.com/ai-news"},
            )
        return None

    async def stream(self, messages, *, max_tokens=None):
        self.captured_messages = messages
        yield {"type": "text", "text": "Based on the fetched article, here is the summary."}
        yield {"type": "usage", "usage": {"input_tokens": 30, "output_tokens": 10}}


class MultiStepFakeSearch:
    provider_name = "fake-search"

    async def search(self, query, *, topic="general", time_range=None, max_results=None, include_domains=None):
        return [
            {
                "title": "AI breakthrough announced",
                "url": "https://example.com/ai-news",
                "snippet": "A major announcement happened today.",
                "published_date": "2026-12-17",
                "score": 0.9,
            }
        ]

    async def extract(self, urls):
        return [
            {
                "title": "AI breakthrough announced",
                "url": urls[0],
                "snippet": "Full article body about the breakthrough.",
                "published_date": None,
                "score": None,
            }
        ]


class CalcFakeLLM:
    provider_name = "fake"
    model = "fake-calc"

    async def decide_search(self, messages):
        return SearchDecision(
            query="calculate (1200*0.18)+45",
            tool="calculate",
            arguments={"expression": "(1200*0.18)+45"},
        )

    async def stream(self, messages, *, max_tokens=None):
        yield {"type": "text", "text": "The total is 261."}
        yield {"type": "usage", "usage": {"input_tokens": 10, "output_tokens": 5}}


def test_feedback_memory_summary_and_stats(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]
    api.send_message(thread_id, "Explain MongoDB indexes simply")
    assistant = api.messages(thread_id)["items"][1]

    feedback = api.client.patch(
        f"/api/threads/{thread_id}/messages/{assistant['message_id']}/feedback",
        json={"rating": "up"},
        headers=api.headers(),
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["feedback"] == "up"

    cleared = api.client.patch(
        f"/api/threads/{thread_id}/messages/{assistant['message_id']}/feedback",
        json={"rating": None},
        headers=api.headers(),
    )
    assert cleared.status_code == 200
    assert cleared.json()["feedback"] is None

    other = make_api(app)
    other.signup(email="other@example.com", name="Other")
    foreign = other.client.patch(
        f"/api/threads/{thread_id}/messages/{assistant['message_id']}/feedback",
        json={"rating": "down"},
        headers=other.headers(),
    )
    assert foreign.status_code == 404

    patched_memory = api.client.patch(
        "/api/memory",
        json={"global_summary": "- **Likes / preferences:** calm trips"},
        headers=api.headers(),
    )
    assert patched_memory.status_code == 200, patched_memory.text
    assert patched_memory.json()["global_summary"].startswith("- **Likes")
    memory = api.client.get("/api/memory")
    assert memory.json()["global_summary"] == patched_memory.json()["global_summary"]

    patched_thread = api.client.patch(
        f"/api/threads/{thread_id}/summary",
        json={"summary": "- **Goals / tasks:** learn MongoDB indexes"},
        headers=api.headers(),
    )
    assert patched_thread.status_code == 200
    assert patched_thread.json()["summary_version"] >= 1

    stats = api.client.get("/api/stats")
    assert stats.status_code == 200
    body = stats.json()
    assert body["message_count"] == 2
    assert body["assistant_count"] == 1
    assert body["thread_count"] == 1
    assert isinstance(body["avg_ttft_ms"], float)


def test_alerts_create_check_dedupes_and_delete(make_app, make_api):
    app = make_app(search_client=MultiStepFakeSearch())
    api = make_api(app)
    api.signup()

    created = api.post(
        "/api/alerts",
        json_body={"query": "Flutter Developer jobs", "location": "Mohali", "time_range": "week"},
    )
    assert created.status_code == 201, created.text
    alert = created.json()
    assert alert["location"] == "Mohali"

    listed = api.client.get("/api/alerts")
    assert listed.status_code == 200
    assert [a["alert_id"] for a in listed.json()] == [alert["alert_id"]]

    first_check = api.post(f"/api/alerts/{alert['alert_id']}/check", json_body={})
    assert first_check.status_code == 200, first_check.text
    assert first_check.json()["new_count"] == 1

    second_check = api.post(f"/api/alerts/{alert['alert_id']}/check", json_body={})
    assert second_check.status_code == 200
    assert second_check.json()["new_count"] == 0
    assert second_check.json()["new_sources"] == []

    deleted = api.delete(f"/api/alerts/{alert['alert_id']}")
    assert deleted.status_code == 204
    assert api.client.get("/api/alerts").json() == []


def test_attachment_upload_then_message_with_retrieval(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    upload = api.client.post(
        f"/api/threads/{thread_id}/attachments",
        files={"file": ("notes.txt", b"Flutter uses Dart. BLoC manages state in Flutter apps.", "text/plain")},
        headers=api.headers(),
    )
    assert upload.status_code == 201, upload.text
    attachment = upload.json()
    assert attachment["name"] == "notes.txt"
    assert attachment["char_count"] > 0
    assert attachment["chunk_count"] >= 1

    listed = api.client.get(f"/api/threads/{thread_id}/attachments")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    events = api.send_message(
        thread_id, "What does the file say about Flutter?", attachment_id=attachment["attachment_id"]
    )
    assert events[-1][0] == "message_complete"

    user_message = api.messages(thread_id)["items"][0]
    part_types = [p["type"] for p in user_message["parts"]]
    assert "file" in part_types
    file_part = [p for p in user_message["parts"] if p["type"] == "file"][0]
    assert file_part["payload"]["name"] == "notes.txt"

    # A follow-up turn without the attachment still retrieves chunks from it.
    api.send_message(thread_id, "How does BLoC relate to Flutter state?")
    assert len(api.messages(thread_id)["items"]) == 4


def test_multi_step_tool_loop_records_trace(make_app, make_api):
    fake_llm = MultiStepFakeLLM()
    app = make_app(llm=fake_llm, search_client=MultiStepFakeSearch())
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "Fetch latest AI news and open top story")
    names = [name for name, _payload in events]
    assert names.count("search_status") == 4  # searching+done for each of 2 steps

    complete = dict(events)["message_complete"]
    tools_used = [t["tool"] for t in complete["tool_trace"]]
    assert tools_used == ["tavily_search", "fetch_url"]
    assert all(t["status"] == "done" for t in complete["tool_trace"])
    assert fake_llm.decide_calls >= 2

    captured = "\n".join(str(m.get("content", "")) for m in fake_llm.captured_messages)
    assert "Full article body" in captured

    assistant = api.messages(thread_id)["items"][1]
    assert [t["tool"] for t in assistant["tool_trace"]] == ["tavily_search", "fetch_url"]
    assert len(assistant["sources"]) == 1  # same URL deduped across steps


def test_calculator_tool_stream():
    async def scenario():
        result = CalculatorTool().evaluate("(1200*0.18)+45")
        assert "261" in result.context

    asyncio.run(scenario())


def test_calculate_decision_in_stream(make_app, make_api):
    bundle = ToolClients(calculator=CalculatorTool())
    app = make_app(llm=CalcFakeLLM(), search_client=None, tool_clients=bundle)
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(thread_id, "Calculate (1200*0.18)+45")
    complete = dict(events)["message_complete"]
    assert complete["tool_trace"][0]["tool"] == "calculate"
    assert "261" in complete["sources"][0]["snippet"]


def test_jobs_tool_uses_job_domains(make_app, make_api):
    captured: dict = {}

    class JobsSearch:
        provider_name = "fake-jobs"

        async def search(self, query, *, topic="general", time_range=None, max_results=None, include_domains=None):
            captured["query"] = query
            captured["domains"] = include_domains
            captured["time_range"] = time_range
            return [
                {
                    "title": "Flutter Developer at Acme",
                    "url": "https://www.linkedin.com/jobs/view/1",
                    "snippet": "Flutter role in Mohali, 1-2 years.",
                    "published_date": "2026-12-17",
                    "score": 0.9,
                }
            ]

    class JobsLLM:
        provider_name = "fake"
        model = "fake-jobs-model"
        calls = 0

        async def decide_search(self, messages):
            JobsLLM.calls += 1
            if JobsLLM.calls == 1:
                return SearchDecision(
                    query="Flutter Developer jobs in Mohali",
                    tool="get_jobs",
                    arguments={
                        "role": "Flutter Developer",
                        "location": "Mohali",
                        "experience": "1-2 years",
                        "time_range": "week",
                    },
                )
            return None

        async def stream(self, messages, *, max_tokens=None):
            yield {"type": "text", "text": "Found a Flutter role in Mohali [1](https://www.linkedin.com/jobs/view/1)."}
            yield {"type": "usage", "usage": {"input_tokens": 12, "output_tokens": 8}}

    app = make_app(llm=JobsLLM(), search_client=JobsSearch())
    api = make_api(app)
    jobs_llm = app.state.llm
    jobs_llm.calls = 0
    api.signup()
    thread_id = api.create_thread()["thread_id"]
    events = api.send_message(thread_id, "Find Flutter developer jobs in Mohali")
    assert captured["domains"] == [
        "linkedin.com",
        "indeed.com",
        "glassdoor.com",
        "internshala.com",
        "naukri.com",
    ]
    complete = dict(events)["message_complete"]
    assert complete["tool_trace"][0]["tool"] == "get_jobs"
    assert complete["sources"][0]["title"] == "Flutter Developer at Acme"
