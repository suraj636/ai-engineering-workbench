from __future__ import annotations

import uuid

import pytest

from app.a2ui import (
    A2UIValidationError,
    A2UIValidator,
    CATALOG_ID_DEFAULT,
    validate_action_request,
    validate_a2ui_messages,
)


def valid_messages():
    return [
        {
            "version": "1.0",
            "createSurface": {
                "surfaceId": "card",
                "catalogId": CATALOG_ID_DEFAULT,
                "sendDataModel": False,
            },
        },
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": "card",
                "components": [
                    {
                        "id": "root",
                        "component": "Column",
                        "children": ["title", "choices", "actions"],
                        "gap": "md",
                    },
                    {
                        "id": "title",
                        "component": "Text",
                        "text": "Pick a destination",
                        "variant": "h2",
                    },
                    {
                        "id": "choices",
                        "component": "ChoiceCards",
                        "options": [
                            {"id": "a", "title": "Alpha", "accent": "emerald", "art": "river"},
                            {"id": "b", "title": "Beta", "accent": "blue", "art": "lake"},
                        ],
                        "value": {"@path": "/selected"},
                    },
                    {
                        "id": "actions",
                        "component": "Row",
                        "children": ["go"],
                        "gap": "sm",
                        "wrap": True,
                    },
                    {
                        "id": "go",
                        "component": "Button",
                        "label": "Show plan",
                        "variant": "primary",
                        "action": {
                            "event": {
                                "name": "show_itinerary",
                                "context": {"destination": {"@path": "/selected"}},
                            }
                        },
                    },
                ],
            },
        },
        {
            "version": "1.0",
            "updateDataModel": {
                "surfaceId": "card",
                "path": "/",
                "value": {"selected": "a"},
            },
        },
    ]


def test_valid_a2ui_sequence_passes():
    validated = validate_a2ui_messages(valid_messages())
    assert len(validated) == 3
    assert validated[0]["createSurface"]["surfaceId"] == "card"


def test_validator_state_persists_across_blocks():
    messages = valid_messages()
    validator = A2UIValidator()
    validator.validate_block(messages[:1])
    validator.validate_block(messages[1:2])
    validator.validate_block(messages[2:])
    assert "card" in validator.surfaces
    # Recreating a live surface is an integrity error.
    with pytest.raises(A2UIValidationError):
        validator.validate_block(messages[:1])


def test_delete_surface_allows_recreate_and_unknown_delete_is_noop():
    messages = valid_messages()
    validator = A2UIValidator()
    validator.validate_block(messages)
    validator.validate_block(
        [{"version": "1.0", "deleteSurface": {"surfaceId": "card"}}]
    )
    assert "card" not in validator.surfaces
    validator.validate_block(
        [{"version": "1.0", "deleteSurface": {"surfaceId": "never_existed"}}]
    )
    validator.validate_block(messages[:1])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda messages: messages[0].update({"version": "0.9"}),
        lambda messages: messages[0].update({"theme": "dark"}),
        lambda messages: messages[0]["createSurface"].update(
            {"catalogId": "https://evil.example/catalog.json"}
        ),
        lambda messages: messages[1]["updateComponents"]["components"][0].update(
            {"component": "Script"}
        ),
        lambda messages: messages[1]["updateComponents"]["components"].append(
            {
                "id": "evil",
                "component": "Text",
                "text": "hi",
                "onClick": "alert(1)",
            }
        ),
        lambda messages: messages[1]["updateComponents"]["components"][4].update(
            {"action": {"event": {"name": "delete_account", "context": {}}}}
        ),
        lambda messages: messages[1]["updateComponents"]["components"].append(
            {
                "id": "missing_ref",
                "component": "Column",
                "children": ["does_not_exist"],
            }
        ),
        lambda messages: messages[1]["updateComponents"]["components"].__setitem__(
            0,
            {
                "id": "root",
                "component": "Column",
                "children": ["title", "does_not_exist"],
            },
        ),
        lambda messages: messages[1]["updateComponents"]["components"][0].update(
            {"children": ["root"]}
        ),
        lambda messages: messages[2]["updateDataModel"].update({"path": "selected"}),
        lambda messages: messages[2]["updateDataModel"].update(
            {"value": {"selected": {"@path": "/nested"}}}
        ),
        lambda messages: messages.append(
            {"version": "1.0", "bogusMessage": {"surfaceId": "card"}}
        ),
    ],
)
def test_invalid_payloads_are_rejected(mutate):
    messages = valid_messages()
    mutate(messages)
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(messages)


def test_payload_without_root_or_duplicate_ids_is_rejected():
    messages = valid_messages()
    messages[1]["updateComponents"]["components"] = [
        {"id": "title", "component": "Text", "text": "No root"}
    ]
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(messages)

    duplicate = valid_messages()
    duplicate[1]["updateComponents"]["components"].append(
        {"id": "title", "component": "Text", "text": "Again"}
    )
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(duplicate)


def test_depth_and_size_limits_are_enforced():
    deep_components = [{"id": "root", "component": "Column", "children": ["c1"]}]
    for index in range(1, 7):
        deep_components.append(
            {
                "id": f"c{index}",
                "component": "Column",
                "children": [f"c{index + 1}" if index < 6 else "leaf"],
            }
        )
    deep_components.append({"id": "leaf", "component": "Text", "text": "end"})
    messages = [
        {"version": "1.0", "createSurface": {"surfaceId": "deep"}},
        {
            "version": "1.0",
            "updateComponents": {"surfaceId": "deep", "components": deep_components},
        },
    ]
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(messages, max_depth=4)
    validate_a2ui_messages(messages, max_depth=10)

    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(valid_messages(), max_payload_bytes=100)


def test_unknown_surface_updates_are_rejected():
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(
            [
                {
                    "version": "1.0",
                    "updateComponents": {
                        "surfaceId": "ghost",
                        "components": [
                            {"id": "root", "component": "Text", "text": "hi"}
                        ],
                    },
                }
            ]
        )
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(
            [
                {
                    "version": "1.0",
                    "updateDataModel": {
                        "surfaceId": "ghost",
                        "path": "/",
                        "value": {},
                    },
                }
            ]
        )


def test_choice_cards_rules():
    messages = valid_messages()
    messages[1]["updateComponents"]["components"][2]["options"] = [
        {"id": "a", "title": "Only one"}
    ]
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(messages)

    duplicate = valid_messages()
    duplicate[1]["updateComponents"]["components"][2]["options"] = [
        {"id": "a", "title": "Alpha"},
        {"id": "a", "title": "Beta"},
    ]
    with pytest.raises(A2UIValidationError):
        validate_a2ui_messages(duplicate)


def test_action_request_validation():
    valid = validate_action_request(
        {"name": "show_itinerary", "context": {"destination": "Rishikesh"}}
    )
    assert valid == {
        "name": "show_itinerary",
        "context": {"destination": "Rishikesh"},
    }
    for invalid in [
        {"name": "delete_account", "context": {}},
        {"name": "show_itinerary", "context": {"destination": {"@path": "/x"}}},
        {"name": "show_itinerary", "context": {}, "extra": True},
        {"name": "show_itinerary", "context": {"blob": "x" * 2500}},
    ]:
        with pytest.raises(A2UIValidationError):
            validate_action_request(invalid)


def test_action_endpoint_continues_conversation_and_validates(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]
    api.send_message(thread_id, "Plan a weekend trip from Delhi")
    messages = api.messages(thread_id)["items"]
    assistant = messages[1]
    message_id = assistant["message_id"]
    request_id = f"req-{uuid.uuid4().hex}"
    payload = {
        "message_id": message_id,
        "request_id": request_id,
        "action": {
            "name": "show_itinerary",
            "context": {"destination": "Nainital", "origin": "Delhi"},
        },
    }

    response = api.post(f"/api/threads/{thread_id}/actions", json_body=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "Show the 2-day itinerary for Nainital"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["assistant_message"]["status"] == "completed"
    assert "2-day plan for Nainital" in body["assistant_message"]["content"]
    assert body["assistant_message"]["suggested_questions"] == [
        "Make a packing list for the trip",
        "Compare this with Mussoorie",
        "Plan a budget-friendly version",
    ]
    assert "```suggestions" not in body["assistant_message"]["content"]
    assert isinstance(body["assistant_message"]["ttft_ms"], int)
    assert body["assistant_message"]["ttft_ms"] >= 0
    assert len(api.messages(thread_id)["items"]) == 4

    # Duplicate request_id returns the same two messages without generating again.
    replay = api.post(f"/api/threads/{thread_id}/actions", json_body=payload)
    assert replay.status_code == 200
    assert replay.json()["user_message"]["message_id"] == body["user_message"]["message_id"]
    assert replay.json()["assistant_message"]["message_id"] == body["assistant_message"]["message_id"]
    assert len(api.messages(thread_id)["items"]) == 4

    # A second interaction continues the thread again.
    compare_id = f"req-{uuid.uuid4().hex}"
    compare = api.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": message_id,
            "request_id": compare_id,
            "action": {
                "name": "compare_options",
                "context": {"destination": "Rishikesh"},
            },
        },
    )
    assert compare.status_code == 200
    assert "comparison" in compare.json()["assistant_message"]["content"].lower()
    assert len(api.messages(thread_id)["items"]) == 6

    unknown_action = api.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": message_id,
            "request_id": f"req-{uuid.uuid4().hex}",
            "action": {"name": "delete_account", "context": {}},
        },
    )
    assert unknown_action.status_code == 400

    unresolved = api.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": message_id,
            "request_id": f"req-{uuid.uuid4().hex}",
            "action": {
                "name": "show_itinerary",
                "context": {"destination": {"@path": "/selected"}},
            },
        },
    )
    assert unresolved.status_code == 400

    user_target = api.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": messages[0]["message_id"],
            "request_id": f"req-{uuid.uuid4().hex}",
            "action": {"name": "continue_chat", "context": {}},
        },
    )
    assert user_target.status_code == 400

    missing_target = api.post(
        f"/api/threads/{thread_id}/actions",
        json_body={
            "message_id": "msg_missing",
            "request_id": f"req-{uuid.uuid4().hex}",
            "action": {"name": "continue_chat", "context": {}},
        },
    )
    assert missing_target.status_code == 404

    # Missing CSRF header is rejected even for valid actions.
    no_csrf = api.client.post(
        f"/api/threads/{thread_id}/actions", json=payload
    )
    assert no_csrf.status_code == 403


def test_action_display_text_helpers():
    from app.services import action_display_text

    assert action_display_text({"name": "show_itinerary", "context": {"destination": "Goa"}}) == "Show the 2-day itinerary for Goa"
    assert "Rishikesh" in action_display_text(
        {"name": "compare_options", "context": {"destination": "Rishikesh"}}
    )
    assert action_display_text({"name": "select_option", "context": {"option": "Lake"}}) == "Select Lake"
    assert action_display_text({"name": "continue_chat", "context": {}}).startswith("Let's continue")
