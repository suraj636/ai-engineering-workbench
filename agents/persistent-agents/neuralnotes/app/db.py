from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .schemas import Entry
from .utils import utc_now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT NOT NULL,
    group_name TEXT NOT NULL,
    name TEXT NOT NULL,
    url TEXT,
    feed_url TEXT,
    baseline_done INTEGER NOT NULL DEFAULT 0,
    last_polled_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (source_id, group_name)
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    group_name TEXT NOT NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    author TEXT,
    published_at TEXT,
    summary TEXT,
    analysis TEXT,
    content TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    discovered_at TEXT NOT NULL,
    processed_at TEXT,
    UNIQUE(group_name, canonical_url)
);

CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(group_name, status);

CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    recipient TEXT,
    html_body TEXT NOT NULL,
    text_body TEXT NOT NULL,
    article_urls TEXT NOT NULL DEFAULT '[]',
    article_meta TEXT NOT NULL DEFAULT '[]',
    artifact_path TEXT,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (email_id) REFERENCES emails(id)
);

CREATE TABLE IF NOT EXISTS feedback_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    article_url TEXT NOT NULL,
    article_title TEXT NOT NULL DEFAULT '',
    sentiment TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (email_id) REFERENCES emails(id)
);

CREATE TABLE IF NOT EXISTS preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    stats TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    local_date TEXT
);

CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'agent',
    surface TEXT NOT NULL DEFAULT 'runtime',
    status TEXT NOT NULL DEFAULT 'ok',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    input_summary TEXT NOT NULL DEFAULT '',
    output_summary TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_traces_kind_started ON traces(kind, started_at);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    surface TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    outcome TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    target TEXT,
    actual TEXT,
    passed INTEGER NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            conn.commit()

    # ------------------------------------------------------------------ sources
    def upsert_source(self, source_id: str, group_name: str, name: str, url: str | None, feed_url: str | None) -> None:
        now = utc_now_iso()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO sources (source_id, group_name, name, url, feed_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id, group_name) DO UPDATE SET
                    name = excluded.name,
                    url = excluded.url,
                    feed_url = excluded.feed_url,
                    updated_at = excluded.updated_at
                """,
                (source_id, group_name, name, url, feed_url, now),
            )
            conn.commit()

    def get_source(self, source_id: str, group_name: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM sources WHERE source_id = ? AND group_name = ?",
                (source_id, group_name),
            ).fetchone()
        return dict(row) if row else None

    def list_sources(self, group_name: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            if group_name:
                rows = conn.execute(
                    "SELECT * FROM sources WHERE group_name = ? ORDER BY name", (group_name,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM sources ORDER BY group_name, name").fetchall()
        return [dict(row) for row in rows]

    def update_source(self, source_id: str, group_name: str, **fields: Any) -> None:
        allowed = {"baseline_done", "last_polled_at", "last_error"}
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return
        values["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{key} = ?" for key in values)
        with closing(self._connect()) as conn:
            conn.execute(
                f"UPDATE sources SET {assignments} WHERE source_id = ? AND group_name = ?",
                [*values.values(), source_id, group_name],
            )
            conn.commit()

    # ----------------------------------------------------------------- articles
    def insert_group_articles(
        self, entries: Iterable[Entry], group_name: str, status: str = "pending"
    ) -> list[dict[str, Any]]:
        now = utc_now_iso()
        inserted_ids: list[int] = []
        with closing(self._connect()) as conn:
            for entry in entries:
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO articles
                        (source_id, group_name, url, canonical_url, title, author,
                         published_at, status, discovered_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry.source_id,
                        group_name,
                        entry.url,
                        entry.canonical_url,
                        entry.title,
                        entry.author,
                        entry.published_at.isoformat() if entry.published_at else None,
                        status,
                        now,
                    ),
                )
                if cursor.rowcount:
                    inserted_ids.append(int(cursor.lastrowid))
            conn.commit()
            if not inserted_ids:
                return []
            placeholders = ",".join("?" for _ in inserted_ids)
            rows = conn.execute(
                f"SELECT * FROM articles WHERE id IN ({placeholders}) ORDER BY id",
                inserted_ids,
            ).fetchall()
        return [dict(row) for row in rows]

    def list_articles_by_status(
        self, group_name: str, statuses: list[str], limit: int | None = None
    ) -> list[dict[str, Any]]:
        if not statuses:
            return []
        placeholders = ",".join("?" for _ in statuses)
        query = f"SELECT * FROM articles WHERE group_name = ? AND status IN ({placeholders}) ORDER BY id"
        params: list[Any] = [group_name, *statuses]
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def get_article(self, article_id: int) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        return dict(row) if row else None

    def get_article_by_canonical(self, group_name: str, canonical_url: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE group_name = ? AND canonical_url = ?",
                (group_name, canonical_url),
            ).fetchone()
        return dict(row) if row else None

    def list_pending_articles(
        self,
        group_name: str,
        source_id: str | None = None,
        limit: int | None = None,
        max_attempts: int = 3,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM articles WHERE group_name = ? AND status = 'pending' AND attempts < ?"
        params: list[Any] = [group_name, max_attempts]
        if source_id:
            query += " AND source_id = ?"
            params.append(source_id)
        query += " ORDER BY discovered_at, id"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def update_article(self, article_id: int, **fields: Any) -> None:
        allowed = {
            "summary",
            "analysis",
            "content",
            "status",
            "attempts",
            "last_error",
            "processed_at",
            "title",
            "author",
            "published_at",
        }
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return
        assignments = ", ".join(f"{key} = ?" for key in values)
        with closing(self._connect()) as conn:
            conn.execute(
                f"UPDATE articles SET {assignments} WHERE id = ?",
                [*values.values(), article_id],
            )
            conn.commit()

    def increment_attempt(self, article_id: int, error: str | None = None) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                "UPDATE articles SET attempts = attempts + 1, last_error = ? WHERE id = ?",
                (error, article_id),
            )
            conn.commit()

    # ------------------------------------------------------------------- emails
    def create_email(
        self,
        *,
        token: str,
        kind: str,
        subject: str,
        recipient: str,
        html_body: str,
        text_body: str,
        article_urls: list[str],
        article_meta: list[dict[str, Any]] | None = None,
        artifact_path: str | None,
        status: str,
        error: str | None = None,
    ) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                """
                INSERT INTO emails
                    (token, kind, subject, recipient, html_body, text_body,
                     article_urls, article_meta, artifact_path, status, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    token,
                    kind,
                    subject,
                    recipient,
                    html_body,
                    text_body,
                    json.dumps(article_urls),
                    json.dumps(article_meta or []),
                    artifact_path,
                    status,
                    error,
                    utc_now_iso(),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def get_email_by_token(self, token: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM emails WHERE token = ?", (token,)).fetchone()
        if not row:
            return None
        email = dict(row)
        email["article_urls"] = json.loads(email["article_urls"] or "[]")
        email["article_meta"] = json.loads(email.get("article_meta") or "[]")
        return email

    def list_emails(self, limit: int = 20) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, token, kind, subject, recipient, article_urls, article_meta, artifact_path, status, error, created_at "
                "FROM emails ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        emails = []
        for row in rows:
            item = dict(row)
            item["article_urls"] = json.loads(item["article_urls"] or "[]")
            item["article_meta"] = json.loads(item.get("article_meta") or "[]")
            emails.append(item)
        return emails

    # ----------------------------------------------------------------- feedback
    def add_feedback(
        self,
        *,
        email_id: int,
        token: str,
        tags: list[str],
        note: str,
        items: list[tuple[str, str, str]],
    ) -> int:
        now = utc_now_iso()
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "INSERT INTO feedback (email_id, token, tags, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (email_id, token, json.dumps(tags), note.strip(), now),
            )
            feedback_id = int(cursor.lastrowid)
            for article_url, article_title, sentiment in items:
                if sentiment not in {"more", "less"}:
                    continue
                conn.execute(
                    "INSERT INTO feedback_items "
                    "(email_id, token, article_url, article_title, sentiment, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (email_id, token, article_url, article_title, sentiment, now),
                )
            conn.commit()
        return feedback_id

    def list_feedback(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM feedback ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["tags"] = json.loads(item["tags"] or "[]")
            output.append(item)
        return output

    def list_feedback_items(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM feedback_items ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def feedback_counts(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT tags FROM feedback").fetchall()
        counts: dict[str, int] = {}
        for row in rows:
            for tag in json.loads(row["tags"] or "[]"):
                counts[tag] = counts.get(tag, 0) + 1
        return counts

    # -------------------------------------------------------------- preferences
    def set_preference(self, key: str, value: Any) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), utc_now_iso()),
            )
            conn.commit()

    def get_preference(self, key: str, default: Any = None) -> Any:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row["value"])

    def list_preferences(self) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT key, value, updated_at FROM preferences ORDER BY key").fetchall()
        return {row["key"]: {"value": json.loads(row["value"]), "updated_at": row["updated_at"]} for row in rows}

    # -------------------------------------------------------------------- state
    def set_state(self, key: str, value: str) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO state (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, utc_now_iso()),
            )
            conn.commit()

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    # --------------------------------------------------------------------- runs
    def start_run(self, kind: str, local_date: str | None = None) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "INSERT INTO runs (kind, status, started_at, local_date) VALUES (?, 'running', ?, ?)",
                (kind, utc_now_iso(), local_date),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, status: str, stats: dict[str, Any], error: str | None = None) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                "UPDATE runs SET status = ?, finished_at = ?, stats = ?, error = ? WHERE id = ?",
                (status, utc_now_iso(), json.dumps(stats), error, run_id),
            )
            conn.commit()

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["stats"] = json.loads(item["stats"] or "{}")
            output.append(item)
        return output

    def mark_interrupted_runs(self) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "UPDATE runs SET status = 'interrupted', finished_at = ?, error = COALESCE(error, 'process restarted mid-run') "
                "WHERE status = 'running'",
                (utc_now_iso(),),
            )
            conn.commit()
            return int(cursor.rowcount or 0)

    def last_successful_run(self, kind: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE kind = ? AND status IN ('ok', 'skipped') ORDER BY id DESC LIMIT 1",
                (kind,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["stats"] = json.loads(item["stats"] or "{}")
        return item

    def count_emails(self) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM emails").fetchone()
        return int(row["n"])

    def count_emails_since(self, since_iso: str) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM emails WHERE created_at >= ?", (since_iso,)).fetchone()
        return int(row["n"])

    def count_emails_with_feedback(self) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(DISTINCT email_id) AS n FROM feedback").fetchone()
        return int(row["n"])

    def count_feedback(self) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM feedback").fetchone()
        return int(row["n"])

    def email_integrity_stats(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN subject = '' THEN 1 ELSE 0 END) AS missing_subject,
                    SUM(CASE WHEN html_body NOT LIKE '%/feedback/%' THEN 1 ELSE 0 END) AS missing_feedback_link
                FROM emails
                """
            ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "missing_subject": int(row["missing_subject"] or 0),
            "missing_feedback_link": int(row["missing_feedback_link"] or 0),
        }

    def count_articles(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT status, COUNT(*) AS n FROM articles GROUP BY status").fetchall()
        return {row["status"]: int(row["n"]) for row in rows}

    def article_status_counts(self, group_name: str) -> dict[str, int]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM articles WHERE group_name = ? GROUP BY status",
                (group_name,),
            ).fetchall()
        return {row["status"]: int(row["n"]) for row in rows}

    # ------------------------------------------------------------------ traces
    def add_trace(
        self,
        *,
        kind: str,
        name: str,
        actor: str = "agent",
        surface: str = "runtime",
        status: str = "ok",
        started_at: str | None = None,
        finished_at: str | None = None,
        duration_ms: int | None = None,
        input_summary: str = "",
        output_summary: str = "",
        metadata: dict[str, Any] | None = None,
        run_id: int | None = None,
    ) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                """
                INSERT INTO traces
                    (run_id, kind, name, actor, surface, status, started_at, finished_at,
                     duration_ms, input_summary, output_summary, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    kind,
                    name,
                    actor,
                    surface,
                    status,
                    started_at or utc_now_iso(),
                    finished_at,
                    duration_ms,
                    (input_summary or "")[:1000],
                    (output_summary or "")[:1000],
                    json.dumps(metadata or {}),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def finish_trace(
        self,
        trace_id: int,
        *,
        status: str,
        output_summary: str = "",
        duration_ms: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with closing(self._connect()) as conn:
            existing = conn.execute("SELECT metadata FROM traces WHERE id = ?", (trace_id,)).fetchone()
            merged = json.loads(existing["metadata"] or "{}") if existing else {}
            merged.update(metadata or {})
            conn.execute(
                "UPDATE traces SET status = ?, finished_at = ?, duration_ms = ?, output_summary = ?, metadata = ? WHERE id = ?",
                (status, utc_now_iso(), duration_ms, (output_summary or "")[:1000], json.dumps(merged), trace_id),
            )
            conn.commit()

    def list_traces(self, limit: int = 50, kind: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            if kind:
                rows = conn.execute(
                    "SELECT * FROM traces WHERE kind = ? ORDER BY id DESC LIMIT ?", (kind, limit)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM traces ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item["metadata"] or "{}")
            output.append(item)
        return output

    def count_traces(self, kind: str | None = None, since_iso: str | None = None) -> int:
        query = "SELECT COUNT(*) AS n FROM traces WHERE 1 = 1"
        params: list[Any] = []
        if kind:
            query += " AND kind = ?"
            params.append(kind)
        if since_iso:
            query += " AND started_at >= ?"
            params.append(since_iso)
        with closing(self._connect()) as conn:
            row = conn.execute(query, params).fetchone()
        return int(row["n"])

    # -------------------------------------------------------------- audit/evals
    def add_audit_event(
        self,
        *,
        actor: str,
        surface: str,
        action: str,
        outcome: str,
        target: str | None = None,
        detail: str | None = None,
    ) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "INSERT INTO audit_events (actor, surface, action, target, outcome, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (actor, surface, action, target, outcome, detail, utc_now_iso()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def list_audit_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def add_eval(
        self,
        *,
        name: str,
        target: str,
        actual: str,
        passed: bool,
        details: str | None = None,
    ) -> int:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "INSERT INTO evals (name, target, actual, passed, details, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (name, target, actual, 1 if passed else 0, details, utc_now_iso()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def list_evals(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM evals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["passed"] = bool(item["passed"])
            output.append(item)
        return output
