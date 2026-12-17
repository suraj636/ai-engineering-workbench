from __future__ import annotations

import json
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    normalized = text.replace("\r\n", "\n")
    for block in normalized.split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


class Api:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.csrf = ""

    def headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = dict(extra or {})
        if self.csrf and "X-CSRF-Token" not in headers:
            headers["X-CSRF-Token"] = self.csrf
        return headers

    def signup(
        self,
        email: str = "ada@example.com",
        password: str = "CorrectHorse1",
        name: str = "Ada Lovelace",
    ) -> dict[str, Any]:
        response = self.client.post(
            "/api/auth/sign-up",
            json={"email": email, "password": password, "name": name},
        )
        assert response.status_code == 201, response.text
        self.csrf = response.json()["csrf_token"]
        self.last_response = response
        return response.json()

    def signin(self, email: str, password: str):
        response = self.client.post(
            "/api/auth/sign-in", json={"email": email, "password": password}
        )
        if response.status_code == 200:
            self.csrf = response.json()["csrf_token"]
        return response

    def post(self, url: str, json_body: Any = None, **kwargs: Any):
        headers = self.headers(kwargs.pop("headers", None))
        return self.client.post(url, json=json_body, headers=headers, **kwargs)

    def delete(self, url: str, **kwargs: Any):
        headers = self.headers(kwargs.pop("headers", None))
        return self.client.delete(url, headers=headers, **kwargs)

    def create_thread(self, title: str | None = None) -> dict[str, Any]:
        response = self.post(
            "/api/threads", json_body={"title": title} if title is not None else {}
        )
        assert response.status_code == 201, response.text
        return response.json()

    def stream_events(
        self,
        thread_id: str,
        content: str,
        *,
        request_id: str | None = None,
        headers: dict[str, str] | None = None,
        attachment_id: str | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], int, dict[str, str]]:
        rid = request_id or f"req-{uuid.uuid4().hex}"
        request_headers = self.headers(headers)
        payload: dict[str, Any] = {"content": content, "request_id": rid}
        if attachment_id:
            payload["attachment_id"] = attachment_id
        with self.client.stream(
            "POST",
            f"/api/threads/{thread_id}/messages/stream",
            json=payload,
            headers=request_headers,
        ) as response:
            status_code = response.status_code
            response_headers = dict(response.headers)
            if status_code != 200:
                response.read()
                return [], status_code, response_headers
            text = "".join(response.iter_text())
        return parse_sse(text), status_code, response_headers

    def send_message(
        self,
        thread_id: str,
        content: str,
        *,
        request_id: str | None = None,
        attachment_id: str | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        events, status_code, _headers = self.stream_events(
            thread_id, content, request_id=request_id, attachment_id=attachment_id
        )
        assert status_code == 200, f"unexpected status {status_code}"
        return events

    def messages(self, thread_id: str, **params: Any) -> dict[str, Any]:
        response = self.client.get(
            f"/api/threads/{thread_id}/messages", params=params
        )
        assert response.status_code == 200, response.text
        return response.json()


def settings_for(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "store_backend": "memory",
        "llm_provider": "mock",
        "rate_limit_enabled": False,
        "frontend_dist_dir": tmp_path / "dist",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return settings_for(tmp_path)


@pytest.fixture
def make_app(tmp_path: Path):
    def _make(**overrides: Any):
        llm = overrides.pop("llm", None)
        kwargs: dict[str, Any] = {}
        if "search_client" in overrides:
            kwargs["search_client"] = overrides.pop("search_client")
        if "tool_clients" in overrides:
            kwargs["tool_clients"] = overrides.pop("tool_clients")
        settings_obj = overrides.pop("settings", None) or settings_for(
            tmp_path, **overrides
        )
        return create_app(settings=settings_obj, llm=llm, **kwargs)

    return _make


@pytest.fixture
def make_api():
    stack = ExitStack()

    def _make(app) -> Api:
        return Api(stack.enter_context(TestClient(app)))

    yield _make
    stack.close()
