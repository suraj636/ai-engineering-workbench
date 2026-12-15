from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT, Settings, SourceConfig, SourcesConfig
from app.llm import MockLLM
from app.schemas import ArticleContent, Entry
from app.utils import canonicalize_url

PROJECT_CONFIG = PROJECT_ROOT / "config"


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "data_dir": tmp_path / "data",
        "sources_file": tmp_path / "sources.yaml",
        "note_style_file": PROJECT_CONFIG / "note_style.md",
        "timezone": "Asia/Kolkata",
        "scheduler_enabled": False,
        "llm_provider": "mock",
        "email_mode": "dry_run",
        "feedback_base_url": "http://testserver",
        "baseline_on_first_poll": True,
        "digest_lookback_hours": 24,
        "max_article_chars": 5000,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_entry(
    source_id: str,
    source_name: str,
    title: str,
    url: str,
    *,
    published_at: datetime | None = None,
    summary: str = "",
) -> Entry:
    return Entry(
        source_id=source_id,
        source_name=source_name,
        title=title,
        url=url,
        canonical_url=canonicalize_url(url),
        published_at=published_at,
        summary=summary,
    )


class FakeFetcher:
    def __init__(self, entries_by_source: dict[str, list[Entry]], texts: dict[str, str] | None = None):
        self.entries_by_source = entries_by_source
        self.texts = texts or {}
        self.discover_calls: list[str] = []
        self.fetch_calls: list[str] = []
        self.closed = False

    def discover(self, source: SourceConfig) -> list[Entry]:
        self.discover_calls.append(source.id)
        return list(self.entries_by_source.get(source.id, []))

    def fetch_article(self, entry: Entry) -> ArticleContent:
        self.fetch_calls.append(entry.url)
        text = self.texts.get(
            entry.url,
            f"# {entry.title}\n\n"
            "This article explains a concrete engineering mechanism with benchmarks and trade-offs. "
            "The approach reduces latency, keeps the architecture simple, and documents open questions. "
            "It includes implementation details, measured numbers, and a clear explanation of the design.",
        )
        return ArticleContent(text=text, title=entry.title, author=entry.author, published_at=entry.published_at)

    def close(self) -> None:
        self.closed = True


class RecordingLLM(MockLLM):
    def __init__(self):
        self.calls: list[dict] = []

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        self.calls.append({"system": system, "user": user, "model": model, "task_key": task_key})
        return super().generate(system=system, user=user, model=model, task_key=task_key)


class FailingOnceLLM(RecordingLLM):
    def __init__(self):
        super().__init__()
        self.failed = False

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        if not self.failed and "TASK: ALERT_SUMMARY" in user:
            self.failed = True
            self.calls.append({"system": system, "user": user, "model": model, "task_key": task_key})
            return "not valid json"
        return super().generate(system=system, user=user, model=model, task_key=task_key)


def simple_sources(alerts: list[SourceConfig] | None = None, digests: list[SourceConfig] | None = None) -> SourcesConfig:
    return SourcesConfig(
        alerts=alerts
        if alerts is not None
        else [
            SourceConfig(
                id="alpha",
                name="Alpha Blog",
                url="https://alpha.example/blog",
                include_regex=r"^/blog/[^/?#]+$",
            )
        ],
        digests=digests
        if digests is not None
        else [
            SourceConfig(
                id="beta",
                name="Beta Notes",
                url="https://beta.example/",
                feed_url="https://beta.example/feed.xml",
            )
        ],
    )


def recent_entry(
    source_id: str = "beta",
    source_name: str = "Beta Notes",
    title: str = "KV Cache Engineering",
    url: str = "https://beta.example/p/kv-cache",
    hours_ago: float = 1,
) -> Entry:
    return make_entry(
        source_id,
        source_name,
        title,
        url,
        published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
    )
