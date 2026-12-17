from __future__ import annotations

from pathlib import Path

from conftest import settings_for


def test_signup_signin_signout_and_me(make_app, make_api):
    app = make_app()
    api = make_api(app)

    signup = api.signup(email="Ada@Example.com", name="Ada Lovelace")
    assert signup["user"]["email"] == "ada@example.com"
    assert signup["user"]["name"] == "Ada Lovelace"
    assert "password_hash" not in signup["user"]
    assert api.client.cookies.get("chatbot_session")
    set_cookie = api.last_response.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie or "samesite=lax" in set_cookie.lower()
    assert "Path=/" in set_cookie

    stored = app.state.store._users[signup["user"]["user_id"]]  # noqa: SLF001
    assert stored["password_hash"] != "CorrectHorse1"
    assert stored["password_hash"].startswith("$argon2")

    me = api.client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "ada@example.com"
    assert me.json()["csrf_token"] == api.csrf

    missing_csrf = api.client.post("/api/auth/sign-out")
    assert missing_csrf.status_code == 403

    signed_out = api.post("/api/auth/sign-out")
    assert signed_out.status_code == 200
    assert signed_out.json() == {"ok": True}
    assert api.client.get("/api/auth/me").status_code == 401

    wrong = api.signin("ada@example.com", "wrong-password")
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Invalid email or password."

    unknown = api.signin("nobody@example.com", "CorrectHorse1")
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "Invalid email or password."

    good = api.signin("ADA@example.com", "CorrectHorse1")
    assert good.status_code == 200
    assert api.client.get("/api/auth/me").status_code == 200


def test_signup_validation_and_duplicate_email(make_app, make_api):
    app = make_app()
    api = make_api(app)
    api.signup(email="person@example.com")

    duplicate = api.client.post(
        "/api/auth/sign-up",
        json={"email": "PERSON@example.com", "password": "AnotherPass1", "name": "Other"},
    )
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]

    invalid_email = api.client.post(
        "/api/auth/sign-up",
        json={"email": "not-an-email", "password": "AnotherPass1"},
    )
    assert invalid_email.status_code == 422

    short_password = api.client.post(
        "/api/auth/sign-up",
        json={"email": "second@example.com", "password": "short"},
    )
    assert short_password.status_code == 422

    extra_field = api.client.post(
        "/api/auth/sign-up",
        json={
            "email": "third@example.com",
            "password": "AnotherPass1",
            "role": "admin",
        },
    )
    assert extra_field.status_code == 422


def test_csrf_and_auth_required_for_threads(make_app, make_api):
    app = make_app()
    api = make_api(app)

    assert api.client.get("/api/threads").status_code == 401
    assert api.client.post("/api/threads", json={}).status_code == 401

    api.signup()
    no_token = api.client.post("/api/threads", json={})
    assert no_token.status_code == 403
    assert "CSRF" in no_token.json()["detail"]

    wrong_token = api.client.post(
        "/api/threads", json={}, headers={"X-CSRF-Token": "wrong"}
    )
    assert wrong_token.status_code == 403

    created = api.post("/api/threads", json_body={})
    assert created.status_code == 201
    # GET is safe and does not require the CSRF header.
    assert api.client.get("/api/threads").status_code == 200

    bad_cursor = api.client.get("/api/threads", params={"cursor": "not-a-cursor"})
    assert bad_cursor.status_code == 400


def test_auth_rate_limit_and_retry_after(tmp_path: Path, make_app, make_api):
    app = make_app(
        settings=settings_for(
            tmp_path,
            rate_limit_enabled=True,
            rate_limit_signup_per_hour=100,
            rate_limit_signin_per_5_minutes=2,
        )
    )
    api = make_api(app)
    api.signup()

    first = api.signin("ada@example.com", "wrong-pass")
    second = api.signin("ada@example.com", "wrong-pass")
    third = api.signin("ada@example.com", "wrong-pass")
    assert first.status_code == 401
    assert second.status_code == 401
    assert third.status_code == 429
    assert third.headers.get("retry-after") == "300"


def test_password_never_returned_in_user_payload(make_app, make_api):
    app = make_app()
    api = make_api(app)
    response = api.signup()
    assert set(response["user"].keys()) == {"user_id", "name", "email", "created_at"}
    me = api.client.get("/api/auth/me").json()
    assert set(me["user"].keys()) == {"user_id", "name", "email", "created_at"}
    assert "password_hash" not in str(me)
    assert "CorrectHorse1" not in str(me)
