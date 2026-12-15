from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Entry:
    source_id: str
    source_name: str
    title: str
    url: str
    canonical_url: str
    published_at: datetime | None = None
    summary: str = ""
    content_html: str = ""
    author: str | None = None


@dataclass
class ArticleContent:
    text: str
    title: str = ""
    author: str | None = None
    published_at: datetime | None = None


@dataclass
class RunResult:
    kind: str
    status: str
    stats: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
