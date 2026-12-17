"""Tiny helpers (time, cursors) the rest of the app leans on."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone


def utc_now() -> datetime:
    """Current UTC time, used everywhere timestamps are stored."""
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    """Coerce any datetime to aware UTC so comparisons never mix naive/aware."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def encode_cursor(sort_value: datetime, item_id: str) -> str:
    """Turn a (time, id) position into an opaque pagination cursor."""
    payload = f"{ensure_utc(sort_value).isoformat()}|{item_id}".encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Read a cursor back into its (time, id) position."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        stamp, item_id = raw.split("|", 1)
        if not item_id:
            raise ValueError("missing id")
        return ensure_utc(datetime.fromisoformat(stamp)), item_id
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Invalid pagination cursor") from exc


def cursor_json(cursor: tuple[datetime, str] | None) -> str | None:
    """String form of a cursor, handy for logging/debugging."""
    if cursor is None:
        return None
    return cursor[0].isoformat() + "|" + cursor[1]


def safe_json(value: object) -> str:
    """Compact JSON dump that keeps non-ASCII text readable."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
