"""Data layer: one Store contract, MongoDB for real runs, memory store for tests."""
from __future__ import annotations

import asyncio
import copy
import inspect
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from .utils import ensure_utc


class DuplicateKeyError(Exception):
    """Raised when a unique constraint is violated."""


def _clean_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip Mongo's _id so stored docs match the API shape."""
    if doc is None:
        return None
    cleaned = dict(doc)
    cleaned.pop("_id", None)
    return cleaned


class Store(ABC):
    """Contract every storage backend must follow."""
    async def connect(self) -> None:  # pragma: no cover - overridden where needed
        """Open the storage connection (no-op for memory)."""
        return None

    async def close(self) -> None:  # pragma: no cover - overridden where needed
        """Close the storage connection."""
        return None

    async def ensure_indexes(self) -> None:
        """Create required indexes if missing."""
        return None

    # --- users ---
    @abstractmethod
    async def create_user(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a user, failing if the email is taken."""
        ...

    @abstractmethod
    async def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Find a user by normalised email."""
        ...

    @abstractmethod
    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Find a user by public user_id."""
        ...

    # --- sessions ---
    @abstractmethod
    async def create_session(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store a new login session."""
        ...

    @abstractmethod
    async def get_session(self, token_hash: str) -> dict[str, Any] | None:
        """Find a session by its token hash."""
        ...

    @abstractmethod
    async def delete_session(self, token_hash: str) -> None:
        """Remove a session (sign-out / expiry)."""
        ...

    # --- threads ---
    @abstractmethod
    async def create_thread(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a new thread."""
        ...

    @abstractmethod
    async def get_thread(
        self, thread_id: str, user_id: str, include_archived: bool = False
    ) -> dict[str, Any] | None:
        """Fetch one thread owned by the user."""
        ...

    @abstractmethod
    async def list_threads(
        self,
        user_id: str,
        limit: int,
        cursor: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """List the user's active threads, newest updated first."""
        ...

    @abstractmethod
    async def update_thread(
        self,
        thread_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a thread, optionally only if expected fields still match."""
        ...

    @abstractmethod
    async def list_threads_for_memory(
        self, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Latest threads that have a summary, for global memory."""
        ...

    @abstractmethod
    async def archive_thread(
        self, thread_id: str, user_id: str, now: datetime
    ) -> dict[str, Any] | None:
        """Mark a thread archived (soft delete)."""
        ...

    # --- messages ---
    @abstractmethod
    async def create_message(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a message into a thread."""
        ...

    @abstractmethod
    async def get_message(
        self,
        message_id: str,
        user_id: str,
        thread_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one message owned by the user (optionally in a thread)."""
        ...

    @abstractmethod
    async def update_message(
        self,
        message_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a message, optionally only if expected fields still match."""
        ...

    @abstractmethod
    async def list_messages_latest(
        self,
        thread_id: str,
        user_id: str,
        limit: int,
        before: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Newest messages first, optionally before a cursor."""
        ...

    @abstractmethod
    async def list_recent_messages(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Most recent completed messages, oldest-to-newest for context."""
        ...

    @abstractmethod
    async def list_messages_for_summary(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Completed messages to summarise, oldest-to-newest."""
        ...

    @abstractmethod
    async def count_messages(self, thread_id: str, user_id: str) -> int:
        """Count completed user/assistant messages in a thread."""
        ...

    @abstractmethod
    async def find_messages_by_request_id(
        self, thread_id: str, user_id: str, request_id: str
    ) -> list[dict[str, Any]]:
        """Find earlier messages sent with the same request_id (idempotency)."""
        ...

    @abstractmethod
    async def has_active_generation(self, thread_id: str, user_id: str) -> bool:
        """True while an assistant reply is pending/streaming."""
        ...

    @abstractmethod
    async def fail_stale_generations(self, now: datetime) -> int:
        """Mark abandoned pending/streaming replies as failed."""
        ...

    # --- user memory ---
    @abstractmethod
    async def get_user_memory(self, user_id: str) -> dict[str, Any] | None:
        """Fetch the user's global memory document, if any."""
        ...

    @abstractmethod
    async def save_user_memory(
        self,
        user_id: str,
        fields: dict[str, Any],
        expected_version: int | None,
    ) -> dict[str, Any] | None:
        """Create or version-check-update the global memory document."""
        ...

    # --- alerts ---
    @abstractmethod
    async def create_alert(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a saved search alert."""
        ...

    @abstractmethod
    async def list_alerts(self, user_id: str) -> list[dict[str, Any]]:
        """List a user's alerts, newest first."""
        ...

    @abstractmethod
    async def get_alert(self, alert_id: str, user_id: str) -> dict[str, Any] | None:
        """Fetch one owned alert."""
        ...

    @abstractmethod
    async def delete_alert(self, alert_id: str, user_id: str) -> bool:
        """Delete one owned alert; True when something was removed."""
        ...

    @abstractmethod
    async def update_alert(
        self, alert_id: str, user_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Patch an owned alert."""
        ...

    # --- attachments ---
    @abstractmethod
    async def create_attachment(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store an uploaded file's extracted text + chunks."""
        ...

    @abstractmethod
    async def get_attachment(
        self, attachment_id: str, user_id: str, thread_id: str | None = None
    ) -> dict[str, Any] | None:
        """Fetch one owned attachment."""
        ...

    @abstractmethod
    async def list_attachments(
        self, thread_id: str, user_id: str
    ) -> list[dict[str, Any]]:
        """List a thread's attachments oldest first (for retrieval)."""
        ...

    # --- generated files ---
    @abstractmethod
    async def create_generated_file(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store one generated downloadable file with its bytes."""
        ...

    @abstractmethod
    async def get_generated_file(
        self,
        file_id: str,
        user_id: str,
        thread_id: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one owned generated file, optionally scoped to a thread/message."""
        ...

    @abstractmethod
    async def list_user_messages(
        self, user_id: str, limit: int = 5000
    ) -> list[dict[str, Any]]:
        """Recent messages across the user's threads (for stats)."""
        ...


class MemoryStore(Store):
    """In-memory store with the same ownership filters as the Mongo implementation."""

    def __init__(self) -> None:
        """Start with empty in-memory dicts."""
        self._lock = asyncio.Lock()
        self._users: dict[str, dict[str, Any]] = {}
        self._email_index: dict[str, str] = {}
        self._sessions: dict[str, dict[str, Any]] = {}
        self._threads: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, dict[str, Any]] = {}
        self._user_memory: dict[str, dict[str, Any]] = {}
        self._alerts: dict[str, dict[str, Any]] = {}
        self._attachments: dict[str, dict[str, Any]] = {}
        self._generated_files: dict[str, dict[str, Any]] = {}

    async def create_user(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a user, failing if the email is taken."""
        async with self._lock:
            if doc["user_id"] in self._users or doc["email"] in self._email_index:
                raise DuplicateKeyError("email already exists")
            self._users[doc["user_id"]] = copy.deepcopy(doc)
            self._email_index[doc["email"]] = doc["user_id"]
            return copy.deepcopy(doc)

    async def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Find a user by normalised email."""
        user_id = self._email_index.get(email)
        if not user_id:
            return None
        return copy.deepcopy(self._users.get(user_id))

    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Find a user by public user_id."""
        return copy.deepcopy(self._users.get(user_id))

    async def create_session(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store a new login session."""
        async with self._lock:
            self._sessions[doc["token_hash"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def get_session(self, token_hash: str) -> dict[str, Any] | None:
        """Find a session by its token hash."""
        return copy.deepcopy(self._sessions.get(token_hash))

    async def delete_session(self, token_hash: str) -> None:
        """Remove a session (sign-out / expiry)."""
        async with self._lock:
            self._sessions.pop(token_hash, None)

    async def create_thread(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a new thread."""
        async with self._lock:
            if doc["thread_id"] in self._threads:
                raise DuplicateKeyError("thread already exists")
            self._threads[doc["thread_id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def get_thread(
        self, thread_id: str, user_id: str, include_archived: bool = False
    ) -> dict[str, Any] | None:
        """Fetch one thread owned by the user."""
        thread = self._threads.get(thread_id)
        if not thread or thread["user_id"] != user_id:
            return None
        if not include_archived and thread.get("status") != "active":
            return None
        return copy.deepcopy(thread)

    async def list_threads(
        self,
        user_id: str,
        limit: int,
        cursor: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """List the user's active threads, newest updated first."""
        items = [
            t
            for t in self._threads.values()
            if t["user_id"] == user_id and t.get("status") == "active"
        ]
        items.sort(
            key=lambda t: (ensure_utc(t["updated_at"]), t["thread_id"]), reverse=True
        )
        if cursor is not None:
            cursor_dt = ensure_utc(cursor[0])
            items = [
                t
                for t in items
                if (ensure_utc(t["updated_at"]), t["thread_id"]) < (cursor_dt, cursor[1])
            ]
        return [copy.deepcopy(t) for t in items[:limit]]

    async def update_thread(
        self,
        thread_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a thread, optionally only if expected fields still match."""
        async with self._lock:
            thread = self._threads.get(thread_id)
            if not thread or thread["user_id"] != user_id:
                return None
            for key, value in (expected or {}).items():
                if thread.get(key) != value:
                    return None
            for key, value in updates.items():
                if key in {"thread_id", "user_id"}:
                    continue
                thread[key] = copy.deepcopy(value)
            return copy.deepcopy(thread)

    async def list_threads_for_memory(
        self, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Latest threads that have a summary, for global memory."""
        items = [
            t
            for t in self._threads.values()
            if t["user_id"] == user_id
            and t.get("status") == "active"
            and isinstance(t.get("summary"), str)
            and t["summary"].strip()
        ]
        items.sort(
            key=lambda t: (ensure_utc(t["updated_at"]), t["thread_id"]), reverse=True
        )
        return [copy.deepcopy(t) for t in items[:limit]]

    async def archive_thread(
        self, thread_id: str, user_id: str, now: datetime
    ) -> dict[str, Any] | None:
        """Mark a thread archived (soft delete)."""
        async with self._lock:
            thread = self._threads.get(thread_id)
            if (
                not thread
                or thread["user_id"] != user_id
                or thread.get("status") != "active"
            ):
                return None
            thread["status"] = "archived"
            thread["updated_at"] = now
            return copy.deepcopy(thread)

    async def create_message(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a message into a thread."""
        async with self._lock:
            if doc["message_id"] in self._messages:
                raise DuplicateKeyError("message already exists")
            self._messages[doc["message_id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def get_message(
        self,
        message_id: str,
        user_id: str,
        thread_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one message owned by the user (optionally in a thread)."""
        message = self._messages.get(message_id)
        if not message or message["user_id"] != user_id:
            return None
        if thread_id is not None and message["thread_id"] != thread_id:
            return None
        return copy.deepcopy(message)

    async def update_message(
        self,
        message_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a message, optionally only if expected fields still match."""
        async with self._lock:
            message = self._messages.get(message_id)
            if not message or message["user_id"] != user_id:
                return None
            for key, value in (expected or {}).items():
                if message.get(key) != value:
                    return None
            for key, value in updates.items():
                if key in {"message_id", "user_id", "thread_id"}:
                    continue
                message[key] = copy.deepcopy(value)
            return copy.deepcopy(message)

    async def list_messages_latest(
        self,
        thread_id: str,
        user_id: str,
        limit: int,
        before: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Newest messages first, optionally before a cursor."""
        items = [
            m
            for m in self._messages.values()
            if m["thread_id"] == thread_id and m["user_id"] == user_id
        ]
        if before is not None:
            before_dt = ensure_utc(before[0])
            items = [
                m
                for m in items
                if (ensure_utc(m["created_at"]), m["message_id"])
                < (before_dt, before[1])
            ]
        items.sort(
            key=lambda m: (ensure_utc(m["created_at"]), m["message_id"]), reverse=True
        )
        return [copy.deepcopy(m) for m in items[:limit]]

    def _messages_ascending_completed(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Shared helper: latest completed messages, oldest-to-newest."""
        items = [
            m
            for m in self._messages.values()
            if m["thread_id"] == thread_id
            and m["user_id"] == user_id
            and m.get("status") == "completed"
            and m.get("role") in {"user", "assistant"}
        ]
        items.sort(key=lambda m: (ensure_utc(m["created_at"]), m["message_id"]))
        return [copy.deepcopy(m) for m in items[-limit:]]

    async def list_recent_messages(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Most recent completed messages, oldest-to-newest for context."""
        return self._messages_ascending_completed(thread_id, user_id, limit)

    async def list_messages_for_summary(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Completed messages to summarise, oldest-to-newest."""
        return self._messages_ascending_completed(thread_id, user_id, limit)

    async def count_messages(self, thread_id: str, user_id: str) -> int:
        """Count completed user/assistant messages in a thread."""
        return sum(
            1
            for m in self._messages.values()
            if m["thread_id"] == thread_id
            and m["user_id"] == user_id
            and m.get("status") == "completed"
            and m.get("role") in {"user", "assistant"}
        )

    async def find_messages_by_request_id(
        self, thread_id: str, user_id: str, request_id: str
    ) -> list[dict[str, Any]]:
        """Find earlier messages sent with the same request_id (idempotency)."""
        if not request_id:
            return []
        items = [
            m
            for m in self._messages.values()
            if m["thread_id"] == thread_id
            and m["user_id"] == user_id
            and m.get("request_id") == request_id
        ]
        items.sort(key=lambda m: (ensure_utc(m["created_at"]), m["message_id"]))
        return [copy.deepcopy(m) for m in items]

    async def has_active_generation(self, thread_id: str, user_id: str) -> bool:
        """True while an assistant reply is pending/streaming."""
        return any(
            m["thread_id"] == thread_id
            and m["user_id"] == user_id
            and m.get("role") == "assistant"
            and m.get("status") in {"pending", "streaming"}
            for m in self._messages.values()
        )

    async def fail_stale_generations(self, now: datetime) -> int:
        """Mark abandoned pending/streaming replies as failed."""
        count = 0
        async with self._lock:
            for message in self._messages.values():
                if message.get("role") == "assistant" and message.get("status") in {
                    "pending",
                    "streaming",
                }:
                    message["status"] = "failed"
                    message["completed_at"] = now
                    message["error_code"] = "interrupted"
                    count += 1
        return count

    async def get_user_memory(self, user_id: str) -> dict[str, Any] | None:
        """Fetch the user's global memory document, if any."""
        return copy.deepcopy(self._user_memory.get(user_id))

    async def save_user_memory(
        self,
        user_id: str,
        fields: dict[str, Any],
        expected_version: int | None,
    ) -> dict[str, Any] | None:
        """Create or version-check-update the global memory document."""
        async with self._lock:
            existing = self._user_memory.get(user_id)
            if expected_version is None:
                if existing is not None:
                    return None
                doc = {"user_id": user_id, **copy.deepcopy(fields)}
                self._user_memory[user_id] = doc
                return copy.deepcopy(doc)
            if existing is None or existing.get("summary_version") != expected_version:
                return None
            updated = {**existing, **copy.deepcopy(fields), "user_id": user_id}
            self._user_memory[user_id] = updated
            return copy.deepcopy(updated)

    async def create_alert(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a saved search alert."""
        async with self._lock:
            if doc["alert_id"] in self._alerts:
                raise DuplicateKeyError("alert already exists")
            self._alerts[doc["alert_id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def list_alerts(self, user_id: str) -> list[dict[str, Any]]:
        """List a user's alerts, newest first."""
        items = [a for a in self._alerts.values() if a["user_id"] == user_id]
        items.sort(key=lambda a: (ensure_utc(a["created_at"]), a["alert_id"]), reverse=True)
        return [copy.deepcopy(a) for a in items]

    async def get_alert(self, alert_id: str, user_id: str) -> dict[str, Any] | None:
        """Fetch one owned alert."""
        alert = self._alerts.get(alert_id)
        if not alert or alert["user_id"] != user_id:
            return None
        return copy.deepcopy(alert)

    async def delete_alert(self, alert_id: str, user_id: str) -> bool:
        """Delete one owned alert; True when something was removed."""
        async with self._lock:
            alert = self._alerts.get(alert_id)
            if not alert or alert["user_id"] != user_id:
                return False
            del self._alerts[alert_id]
            return True

    async def update_alert(
        self, alert_id: str, user_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Patch an owned alert."""
        async with self._lock:
            alert = self._alerts.get(alert_id)
            if not alert or alert["user_id"] != user_id:
                return None
            for key, value in updates.items():
                if key not in {"alert_id", "user_id"}:
                    alert[key] = copy.deepcopy(value)
            return copy.deepcopy(alert)

    async def create_attachment(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store an uploaded file's extracted text + chunks."""
        async with self._lock:
            if doc["attachment_id"] in self._attachments:
                raise DuplicateKeyError("attachment already exists")
            self._attachments[doc["attachment_id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def get_attachment(
        self, attachment_id: str, user_id: str, thread_id: str | None = None
    ) -> dict[str, Any] | None:
        """Fetch one owned attachment."""
        doc = self._attachments.get(attachment_id)
        if not doc or doc["user_id"] != user_id:
            return None
        if thread_id is not None and doc["thread_id"] != thread_id:
            return None
        return copy.deepcopy(doc)

    async def list_attachments(
        self, thread_id: str, user_id: str
    ) -> list[dict[str, Any]]:
        """List a thread's attachments oldest first (for retrieval)."""
        items = [
            a
            for a in self._attachments.values()
            if a["thread_id"] == thread_id and a["user_id"] == user_id
        ]
        items.sort(key=lambda a: (ensure_utc(a["created_at"]), a["attachment_id"]))
        return [copy.deepcopy(a) for a in items]

    async def create_generated_file(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store one generated downloadable file with its bytes."""
        async with self._lock:
            if doc["file_id"] in self._generated_files:
                raise DuplicateKeyError("generated file already exists")
            self._generated_files[doc["file_id"]] = copy.deepcopy(doc)
            return copy.deepcopy(doc)

    async def get_generated_file(
        self,
        file_id: str,
        user_id: str,
        thread_id: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one owned generated file, optionally scoped to a thread/message."""
        doc = self._generated_files.get(file_id)
        if not doc or doc["user_id"] != user_id:
            return None
        if thread_id is not None and doc["thread_id"] != thread_id:
            return None
        if message_id is not None and doc["message_id"] != message_id:
            return None
        return copy.deepcopy(doc)

    async def list_user_messages(
        self, user_id: str, limit: int = 5000
    ) -> list[dict[str, Any]]:
        """Recent messages across the user's threads (for stats)."""
        items = [m for m in self._messages.values() if m["user_id"] == user_id]
        items.sort(key=lambda m: (ensure_utc(m["created_at"]), m["message_id"]), reverse=True)
        return [copy.deepcopy(m) for m in items[:limit]]


class MongoStore(Store):
    """Async MongoDB implementation. Collections are scoped by user_id on every read/update."""

    def __init__(
        self,
        uri: str,
        db_name: str,
        timeout_ms: int = 5000,
    ) -> None:
        """Remember the Mongo URI/db and timeout for connect()."""
        self.uri = uri
        self.db_name = db_name
        self.timeout_ms = timeout_ms
        self.client: Any = None
        self.db: Any = None

    async def connect(self) -> None:
        """Connect to MongoDB and ping it once."""
        from pymongo import AsyncMongoClient

        self.client = AsyncMongoClient(
            self.uri,
            serverSelectionTimeoutMS=self.timeout_ms,
            tz_aware=True,
        )
        self.db = self.client[self.db_name]
        await self.db.command("ping")

    async def close(self) -> None:
        """Close the Mongo client."""
        if self.client is not None:
            result = self.client.close()
            if inspect.isawaitable(result):
                await result
        self.client = None
        self.db = None

    @property
    def users(self) -> Any:
        """The users collection handle."""
        return self.db["users"]

    @property
    def sessions(self) -> Any:
        """The sessions collection handle."""
        return self.db["sessions"]

    @property
    def threads(self) -> Any:
        """The threads collection handle."""
        return self.db["threads"]

    @property
    def messages(self) -> Any:
        """The messages collection handle."""
        return self.db["messages"]

    @property
    def user_memory(self) -> Any:
        """The user-memory collection handle."""
        return self.db["user_memory"]

    @property
    def alerts(self) -> Any:
        """The alerts collection handle."""
        return self.db["alerts"]

    @property
    def attachments(self) -> Any:
        """The attachments collection handle."""
        return self.db["attachments"]

    @property
    def generated_files(self) -> Any:
        """The generated-files collection handle."""
        return self.db["generated_files"]

    async def ensure_indexes(self) -> None:
        """Create all unique + compound indexes the queries rely on."""
        from pymongo import ASCENDING, DESCENDING

        await self.users.create_index("user_id", unique=True, name="uniq_user_id")
        await self.users.create_index("email", unique=True, name="uniq_email")

        await self.sessions.create_index("token_hash", unique=True, name="uniq_token_hash")
        await self.sessions.create_index(
            "expires_at", expireAfterSeconds=0, name="session_ttl"
        )

        await self.threads.create_index("thread_id", unique=True, name="uniq_thread_id")
        await self.threads.create_index(
            [("user_id", ASCENDING), ("updated_at", DESCENDING), ("thread_id", DESCENDING)],
            name="user_threads_updated",
        )

        await self.messages.create_index("message_id", unique=True, name="uniq_message_id")
        await self.messages.create_index(
            [
                ("thread_id", ASCENDING),
                ("created_at", ASCENDING),
                ("message_id", ASCENDING),
            ],
            name="thread_messages_order",
        )
        await self.messages.create_index(
            [
                ("user_id", ASCENDING),
                ("thread_id", ASCENDING),
                ("created_at", ASCENDING),
                ("message_id", ASCENDING),
            ],
            name="user_thread_messages",
        )
        await self.messages.create_index(
            [
                ("thread_id", ASCENDING),
                ("user_id", ASCENDING),
                ("request_id", ASCENDING),
            ],
            name="request_lookup",
        )

        await self.user_memory.create_index(
            "user_id", unique=True, name="uniq_user_memory"
        )
        await self.alerts.create_index("alert_id", unique=True, name="uniq_alert_id")
        await self.alerts.create_index(
            [("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_alerts"
        )
        await self.attachments.create_index(
            "attachment_id", unique=True, name="uniq_attachment_id"
        )
        await self.attachments.create_index(
            [("user_id", ASCENDING), ("thread_id", ASCENDING)], name="user_thread_attachments"
        )
        await self.generated_files.create_index(
            "file_id", unique=True, name="uniq_generated_file_id"
        )
        await self.generated_files.create_index(
            [
                ("user_id", ASCENDING),
                ("thread_id", ASCENDING),
                ("message_id", ASCENDING),
                ("created_at", ASCENDING),
            ],
            name="user_thread_message_files",
        )

    async def create_user(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a user, failing if the email is taken."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.users.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("email already exists") from exc
        return copy.deepcopy(doc)

    async def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Find a user by normalised email."""
        return _clean_doc(await self.users.find_one({"email": email}, {"_id": 0}))

    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Find a user by public user_id."""
        return _clean_doc(await self.users.find_one({"user_id": user_id}, {"_id": 0}))

    async def create_session(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store a new login session."""
        await self.sessions.insert_one(dict(doc))
        return copy.deepcopy(doc)

    async def get_session(self, token_hash: str) -> dict[str, Any] | None:
        """Find a session by its token hash."""
        return _clean_doc(
            await self.sessions.find_one({"token_hash": token_hash}, {"_id": 0})
        )

    async def delete_session(self, token_hash: str) -> None:
        """Remove a session (sign-out / expiry)."""
        await self.sessions.delete_one({"token_hash": token_hash})

    async def create_thread(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a new thread."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.threads.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("thread already exists") from exc
        return copy.deepcopy(doc)

    async def get_thread(
        self, thread_id: str, user_id: str, include_archived: bool = False
    ) -> dict[str, Any] | None:
        """Fetch one thread owned by the user."""
        query: dict[str, Any] = {"thread_id": thread_id, "user_id": user_id}
        if not include_archived:
            query["status"] = "active"
        return _clean_doc(await self.threads.find_one(query, {"_id": 0}))

    async def list_threads(
        self,
        user_id: str,
        limit: int,
        cursor: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """List the user's active threads, newest updated first."""
        query: dict[str, Any] = {"user_id": user_id, "status": "active"}
        if cursor is not None:
            cursor_dt, cursor_id = ensure_utc(cursor[0]), cursor[1]
            query["$or"] = [
                {"updated_at": {"$lt": cursor_dt}},
                {"updated_at": cursor_dt, "thread_id": {"$lt": cursor_id}},
            ]
        docs = await self.threads.find(query, {"_id": 0}).sort(
            [("updated_at", -1), ("thread_id", -1)]
        ).limit(limit).to_list(length=limit)
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]

    async def update_thread(
        self,
        thread_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a thread, optionally only if expected fields still match."""
        from pymongo import ReturnDocument

        query: dict[str, Any] = {"thread_id": thread_id, "user_id": user_id}
        for key, value in (expected or {}).items():
            query[key] = value
        safe_updates = {
            k: v for k, v in updates.items() if k not in {"thread_id", "user_id"}
        }
        doc = await self.threads.find_one_and_update(
            query,
            {"$set": safe_updates},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        return _clean_doc(doc)

    async def list_threads_for_memory(
        self, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Latest threads that have a summary, for global memory."""
        query = {
            "user_id": user_id,
            "status": "active",
            "summary": {"$type": "string", "$nin": [""]},
        }
        docs = await self.threads.find(query, {"_id": 0}).sort(
            [("updated_at", -1), ("thread_id", -1)]
        ).limit(limit).to_list(length=limit)
        return [_clean_doc(d) for d in docs if d is not None][:limit]  # type: ignore[misc]

    async def archive_thread(
        self, thread_id: str, user_id: str, now: datetime
    ) -> dict[str, Any] | None:
        """Mark a thread archived (soft delete)."""
        from pymongo import ReturnDocument

        doc = await self.threads.find_one_and_update(
            {"thread_id": thread_id, "user_id": user_id, "status": "active"},
            {"$set": {"status": "archived", "updated_at": now}},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        return _clean_doc(doc)

    async def create_message(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a message into a thread."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.messages.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("message already exists") from exc
        return copy.deepcopy(doc)

    async def get_message(
        self,
        message_id: str,
        user_id: str,
        thread_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one message owned by the user (optionally in a thread)."""
        query: dict[str, Any] = {"message_id": message_id, "user_id": user_id}
        if thread_id is not None:
            query["thread_id"] = thread_id
        return _clean_doc(await self.messages.find_one(query, {"_id": 0}))

    async def update_message(
        self,
        message_id: str,
        user_id: str,
        updates: dict[str, Any],
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Patch a message, optionally only if expected fields still match."""
        from pymongo import ReturnDocument

        query: dict[str, Any] = {"message_id": message_id, "user_id": user_id}
        for key, value in (expected or {}).items():
            query[key] = value
        safe_updates = {
            k: v
            for k, v in updates.items()
            if k not in {"message_id", "user_id", "thread_id"}
        }
        doc = await self.messages.find_one_and_update(
            query,
            {"$set": safe_updates},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        return _clean_doc(doc)

    async def list_messages_latest(
        self,
        thread_id: str,
        user_id: str,
        limit: int,
        before: tuple[datetime, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Newest messages first, optionally before a cursor."""
        query: dict[str, Any] = {"thread_id": thread_id, "user_id": user_id}
        if before is not None:
            before_dt, before_id = ensure_utc(before[0]), before[1]
            query["$or"] = [
                {"created_at": {"$lt": before_dt}},
                {"created_at": before_dt, "message_id": {"$lt": before_id}},
            ]
        docs = await self.messages.find(query, {"_id": 0}).sort(
            [("created_at", -1), ("message_id", -1)]
        ).limit(limit).to_list(length=limit)
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]

    async def _latest_completed_ascending(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Shared helper: latest completed messages, oldest-to-newest."""
        docs = await self.messages.find(
            {
                "thread_id": thread_id,
                "user_id": user_id,
                "status": "completed",
                "role": {"$in": ["user", "assistant"]},
            },
            {"_id": 0},
        ).sort([("created_at", -1), ("message_id", -1)]).limit(limit).to_list(
            length=limit
        )
        cleaned = [_clean_doc(d) for d in docs if d is not None]
        cleaned.reverse()
        return cleaned  # type: ignore[return-value]

    async def list_recent_messages(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Most recent completed messages, oldest-to-newest for context."""
        return await self._latest_completed_ascending(thread_id, user_id, limit)

    async def list_messages_for_summary(
        self, thread_id: str, user_id: str, limit: int
    ) -> list[dict[str, Any]]:
        """Completed messages to summarise, oldest-to-newest."""
        return await self._latest_completed_ascending(thread_id, user_id, limit)

    async def count_messages(self, thread_id: str, user_id: str) -> int:
        """Count completed user/assistant messages in a thread."""
        return int(
            await self.messages.count_documents(
                {
                    "thread_id": thread_id,
                    "user_id": user_id,
                    "status": "completed",
                    "role": {"$in": ["user", "assistant"]},
                }
            )
        )

    async def find_messages_by_request_id(
        self, thread_id: str, user_id: str, request_id: str
    ) -> list[dict[str, Any]]:
        """Find earlier messages sent with the same request_id (idempotency)."""
        if not request_id:
            return []
        docs = await self.messages.find(
            {"thread_id": thread_id, "user_id": user_id, "request_id": request_id},
            {"_id": 0},
        ).sort([("created_at", 1), ("message_id", 1)]).to_list(length=50)
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]

    async def has_active_generation(self, thread_id: str, user_id: str) -> bool:
        """True while an assistant reply is pending/streaming."""
        doc = await self.messages.find_one(
            {
                "thread_id": thread_id,
                "user_id": user_id,
                "role": "assistant",
                "status": {"$in": ["pending", "streaming"]},
            },
            {"_id": 0, "message_id": 1},
        )
        return doc is not None

    async def fail_stale_generations(self, now: datetime) -> int:
        """Mark abandoned pending/streaming replies as failed."""
        result = await self.messages.update_many(
            {"role": "assistant", "status": {"$in": ["pending", "streaming"]}},
            {"$set": {"status": "failed", "completed_at": now, "error_code": "interrupted"}},
        )
        return int(result.modified_count)

    async def get_user_memory(self, user_id: str) -> dict[str, Any] | None:
        """Fetch the user's global memory document, if any."""
        return _clean_doc(
            await self.user_memory.find_one({"user_id": user_id}, {"_id": 0})
        )

    async def save_user_memory(
        self,
        user_id: str,
        fields: dict[str, Any],
        expected_version: int | None,
    ) -> dict[str, Any] | None:
        """Create or version-check-update the global memory document."""
        from pymongo import ReturnDocument
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        if expected_version is None:
            doc = {"user_id": user_id, **fields}
            try:
                await self.user_memory.insert_one(dict(doc))
            except PyMongoDuplicateKeyError:
                return None
            return copy.deepcopy(doc)
        doc = await self.user_memory.find_one_and_update(
            {"user_id": user_id, "summary_version": expected_version},
            {"$set": dict(fields)},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        return _clean_doc(doc)

    async def create_alert(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Insert a saved search alert."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.alerts.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("alert already exists") from exc
        return copy.deepcopy(doc)

    async def list_alerts(self, user_id: str) -> list[dict[str, Any]]:
        """List a user's alerts, newest first."""
        docs = await self.alerts.find({"user_id": user_id}, {"_id": 0}).sort(
            [("created_at", -1), ("alert_id", -1)]
        ).to_list(length=200)
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]

    async def get_alert(self, alert_id: str, user_id: str) -> dict[str, Any] | None:
        """Fetch one owned alert."""
        return _clean_doc(
            await self.alerts.find_one(
                {"alert_id": alert_id, "user_id": user_id}, {"_id": 0}
            )
        )

    async def delete_alert(self, alert_id: str, user_id: str) -> bool:
        """Delete one owned alert; True when something was removed."""
        result = await self.alerts.delete_one(
            {"alert_id": alert_id, "user_id": user_id}
        )
        return result.deleted_count > 0

    async def update_alert(
        self, alert_id: str, user_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Patch an owned alert."""
        from pymongo import ReturnDocument

        safe_updates = {
            k: v for k, v in updates.items() if k not in {"alert_id", "user_id"}
        }
        doc = await self.alerts.find_one_and_update(
            {"alert_id": alert_id, "user_id": user_id},
            {"$set": safe_updates},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        return _clean_doc(doc)

    async def create_attachment(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store an uploaded file's extracted text + chunks."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.attachments.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("attachment already exists") from exc
        return copy.deepcopy(doc)

    async def get_attachment(
        self, attachment_id: str, user_id: str, thread_id: str | None = None
    ) -> dict[str, Any] | None:
        """Fetch one owned attachment."""
        query: dict[str, Any] = {"attachment_id": attachment_id, "user_id": user_id}
        if thread_id is not None:
            query["thread_id"] = thread_id
        return _clean_doc(await self.attachments.find_one(query, {"_id": 0}))

    async def list_attachments(
        self, thread_id: str, user_id: str
    ) -> list[dict[str, Any]]:
        """List a thread's attachments oldest first (for retrieval)."""
        docs = await self.attachments.find(
            {"thread_id": thread_id, "user_id": user_id}, {"_id": 0}
        ).sort([("created_at", 1), ("attachment_id", 1)]).to_list(length=200)
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]

    async def create_generated_file(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Store one generated downloadable file with its bytes."""
        from pymongo.errors import DuplicateKeyError as PyMongoDuplicateKeyError

        try:
            await self.generated_files.insert_one(dict(doc))
        except PyMongoDuplicateKeyError as exc:
            raise DuplicateKeyError("generated file already exists") from exc
        return copy.deepcopy(doc)

    async def get_generated_file(
        self,
        file_id: str,
        user_id: str,
        thread_id: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one owned generated file, optionally scoped to a thread/message."""
        query: dict[str, Any] = {"file_id": file_id, "user_id": user_id}
        if thread_id is not None:
            query["thread_id"] = thread_id
        if message_id is not None:
            query["message_id"] = message_id
        return _clean_doc(await self.generated_files.find_one(query, {"_id": 0}))

    async def list_user_messages(
        self, user_id: str, limit: int = 5000
    ) -> list[dict[str, Any]]:
        """Recent messages across the user's threads (for stats)."""
        docs = await self.messages.find(
            {"user_id": user_id}, {"_id": 0}
        ).sort([("created_at", -1), ("message_id", -1)]).limit(limit).to_list(
            length=limit
        )
        return [_clean_doc(d) for d in docs if d is not None]  # type: ignore[misc]
