"""Password/session helpers and the small in-process rate limiter."""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from .utils import utc_now

_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
_DUMMY_HASH = _hasher.hash("chat-bot-timing-equalizer")


def normalize_email(email: str) -> str:
    """Lowercase/strip emails so accounts can't duplicate by casing."""
    return email.strip().lower()


def hash_password(password: str) -> str:
    """Hash a new password with Argon2id for storage."""
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a login attempt against the stored hash."""
    try:
        return _hasher.verify(stored_hash, password)
    except (VerificationError, ValueError, TypeError):
        return False


def verify_dummy_password(password: str) -> None:
    """Spend comparable time when an account does not exist."""
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except Exception:  # noqa: BLE001 - timing helper only
        return None


def hash_session_token(raw_token: str) -> str:
    """Hash the cookie token so the DB never holds a usable token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def new_session(user_id: str, ttl_hours: int) -> tuple[str, dict[str, Any]]:
    """Create a fresh session record plus its raw cookie token."""
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    now = utc_now()
    doc = {
        "token_hash": hash_session_token(raw_token),
        "user_id": user_id,
        "csrf_token": csrf_token,
        "created_at": now,
        "expires_at": now + timedelta(hours=ttl_hours),
    }
    return raw_token, doc


def session_is_valid(session: dict[str, Any], now: datetime | None = None) -> bool:
    """True only if the session exists and hasn't expired."""
    current = now or utc_now()
    expires_at = session.get("expires_at")
    if not isinstance(expires_at, datetime):
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=current.tzinfo)
    return expires_at > current


def new_id(prefix: str) -> str:
    """Mint a prefixed random id like usr_/th_/msg_."""
    return f"{prefix}_{secrets.token_hex(12)}"


class RateLimiter:
    """Small sliding-window limiter for the single-process MVP."""

    def __init__(self) -> None:
        """Start with empty per-key hit buckets."""
        self._lock = asyncio.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def allow(self, key: str, limit: int, window_seconds: float) -> bool:
        """Record a hit and say whether it's within the limit."""
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            if len(self._hits) > 20000:
                self._prune(cutoff)
            return True

    def _prune(self, cutoff: float) -> None:
        """Drop expired buckets so the limiter map stays small."""
        stale = [key for key, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
        for key in stale:
            self._hits.pop(key, None)
