from __future__ import annotations

import uuid


def test_thread_crud_and_cross_user_isolation(make_app, make_api):
    app = make_app()
    alice = make_api(app)
    bob = make_api(app)
    alice.signup(email="alice@example.com", name="Alice")
    bob.signup(email="bob@example.com", name="Bob")

    thread = alice.create_thread()
    thread_id = thread["thread_id"]
    assert thread["title"] == "New chat"
    assert alice.client.get(f"/api/threads/{thread_id}").status_code == 200

    # Bob cannot see, read, post to, or delete Alice's thread or its messages.
    assert bob.client.get(f"/api/threads/{thread_id}").status_code == 404
    assert bob.client.get(f"/api/threads/{thread_id}/messages").status_code == 404
    events, status, _ = bob.stream_events(thread_id, "Hello from Bob")
    assert status == 404 and events == []
    assert bob.delete(f"/api/threads/{thread_id}").status_code == 404
    assert bob.client.get("/api/threads").json()["items"] == []

    alice.send_message(thread_id, "Hello from Alice")
    messages = alice.messages(thread_id)["items"]
    assert len(messages) == 2
    assistant = messages[1]
    assert "user_id" not in assistant
    assert assistant["role"] == "assistant"

    bob_action = bob.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": assistant["message_id"],
            "request_id": f"req-{uuid.uuid4().hex}",
            "action": {"name": "continue_chat", "context": {}},
        },
    )
    assert bob_action.status_code == 404

    deleted = alice.delete(f"/api/threads/{thread_id}")
    assert deleted.status_code == 204
    assert alice.client.get(f"/api/threads/{thread_id}").status_code == 404
    assert alice.client.get("/api/threads").json()["items"] == []
    archived = app.state.store._threads[thread_id]  # noqa: SLF001
    assert archived["status"] == "archived"


def test_thread_list_cursor_pagination(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()

    created = [api.create_thread(title=f"Thread {index}") for index in range(1, 5)]
    first = api.client.get("/api/threads", params={"limit": 2})
    assert first.status_code == 200
    first_body = first.json()
    assert len(first_body["items"]) == 2
    assert first_body["next_cursor"]

    second = api.client.get(
        "/api/threads", params={"limit": 2, "cursor": first_body["next_cursor"]}
    )
    assert second.status_code == 200
    second_body = second.json()
    assert len(second_body["items"]) == 2
    assert second_body["next_cursor"] is None

    seen = {item["thread_id"] for item in first_body["items"] + second_body["items"]}
    assert seen == {thread["thread_id"] for thread in created}


def test_stream_persistence_and_message_history_pagination(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread = api.create_thread()
    thread_id = thread["thread_id"]

    for index in range(3):
        events = api.send_message(thread_id, f"Simple question number {index + 1}")
        assert events[0][0] == "message_start"
        assert events[-1][0] == "message_complete"

    thread_after = api.client.get(f"/api/threads/{thread_id}").json()
    assert thread_after["title"] != "New chat"
    assert thread_after["title"].startswith("Simple question")

    all_messages = api.messages(thread_id, limit=50)["items"]
    assert len(all_messages) == 6
    assert [message["role"] for message in all_messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    # created_at ordering: user before its assistant reply
    for index in range(0, 6, 2):
        assert all_messages[index]["created_at"] <= all_messages[index + 1]["created_at"]
        assert all_messages[index]["status"] == "completed"
        assert all_messages[index + 1]["status"] == "completed"
        assert all_messages[index + 1]["usage"]["output_tokens"] > 0

    page_one = api.messages(thread_id, limit=2)
    assert [m["message_id"] for m in page_one["items"]] == [
        all_messages[4]["message_id"],
        all_messages[5]["message_id"],
    ]
    assert page_one["next_cursor"]

    collected = [m["message_id"] for m in page_one["items"]]
    cursor = page_one["next_cursor"]
    pages = 1
    while cursor:
        page = api.messages(thread_id, limit=2, cursor=cursor)
        assert page["items"] == sorted(
            page["items"], key=lambda item: (item["created_at"], item["message_id"])
        )
        collected = [m["message_id"] for m in page["items"]] + collected
        cursor = page["next_cursor"]
        pages += 1
        assert pages <= 5
    assert collected == [message["message_id"] for message in all_messages]


def test_thread_title_preserved_when_given(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread = api.create_thread(title="My custom title")
    assert thread["title"] == "My custom title"
    api.send_message(thread["thread_id"], "Plan a weekend trip from Delhi")
    assert (
        api.client.get(f"/api/threads/{thread['thread_id']}").json()["title"]
        == "My custom title"
    )
