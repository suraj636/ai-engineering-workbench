"""Pydantic contracts shared by the API, workflow, and storage layers."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


TERMINAL_STATUSES = {JobStatus.COMPLETED, JobStatus.NEEDS_REVIEW, JobStatus.FAILED}


class Stage(str, Enum):
    QUEUED = "queued"
    FETCH_HOMEPAGE = "fetch_homepage"
    DISCOVER_URLS = "discover_urls"
    CRAWL_PAGES = "crawl_pages"
    AGGREGATE_CONTENT = "aggregate_content"
    CALCULATE_TOKENS = "calculate_tokens"
    SYNTHESIZE_CONTENT = "synthesize_content"
    SAVE_KNOWLEDGEBASE = "save_knowledgebase"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class CrawlOptions(BaseModel):
    max_depth: int = Field(default=2, ge=0, le=8)
    max_pages: int = Field(default=400, ge=1, le=5000)
    concurrency: int = Field(default=12, ge=1, le=24)
    batch_size: int = Field(default=50, ge=1, le=200)
    page_content_cap_chars: int = Field(default=0, ge=0, le=500_000)
    dynamic_content: bool = False
    discover_sitemaps: bool = False
    scan_full_page: bool = False


def _validate_homepage(value: str) -> str:
    raw = value.strip()
    if not raw:
        raise ValueError("homepage_url is required")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("homepage_url must be an absolute http(s) URL")
    if any(ch.isspace() for ch in raw):
        raise ValueError("homepage_url cannot contain whitespace")
    return raw


class CrawlStartRequest(BaseModel):
    homepage_url: str
    options: CrawlOptions = Field(default_factory=CrawlOptions)

    @field_validator("homepage_url")
    @classmethod
    def valid_homepage(cls, value: str) -> str:
        return _validate_homepage(value)


class CrawledPage(BaseModel):
    url: str
    final_url: str
    title: str = ""
    depth: int = 0
    status_code: int | None = None
    markdown: str = ""
    text: str = ""
    characters: int = 0
    html: str = Field(default="", exclude=True)
    links: list[str] = Field(default_factory=list)
    nav_sections: list[dict[str, Any]] = Field(default_factory=list)
    dynamic_sections: list[str] = Field(default_factory=list)
    error: str | None = None
    crawled_at: datetime = Field(default_factory=utc_now)

    @property
    def success(self) -> bool:
        return self.error is None and bool(self.text.strip())


class PageFailure(BaseModel):
    url: str
    depth: int
    error: str
    status_code: int | None = None
    attempts: int = 1


class StageEvent(BaseModel):
    stage: str
    message: str
    at: datetime = Field(default_factory=utc_now)


class Progress(BaseModel):
    discovered: int = 0
    crawled: int = 0
    failed: int = 0
    pending: int = 0
    extracted_characters: int = 0
    estimated_tokens: int = 0
    route: Literal["single_pass", "chunked", "nlp", "pending"] = "pending"


class JobRecord(BaseModel):
    job_id: str
    homepage_url: str
    options: CrawlOptions
    status: JobStatus = JobStatus.QUEUED
    stage: str = Stage.QUEUED.value
    message: str = "Queued"
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: Progress = Field(default_factory=Progress)
    route: str | None = None
    pages: list[CrawledPage] = Field(default_factory=list)
    failures: list[PageFailure] = Field(default_factory=list)
    discovered_urls: list[str] = Field(default_factory=list)
    graph: list[dict[str, Any]] = Field(default_factory=list)
    stage_history: list[StageEvent] = Field(default_factory=list)
    knowledgebase_filename: str | None = None
    error: str | None = None
    revision_notes: list[str] = Field(default_factory=list)


class JobSummary(BaseModel):
    job_id: str
    homepage_url: str
    status: JobStatus
    stage: str
    message: str
    created_at: datetime
    updated_at: datetime
    progress: Progress
    route: str | None = None
    knowledgebase_filename: str | None = None
    error: str | None = None


class PageStatus(BaseModel):
    url: str
    final_url: str
    title: str = ""
    depth: int = 0
    status: Literal["crawled", "empty", "failed"] = "crawled"
    characters: int = 0
    error: str | None = None


class JobStatusResponse(BaseModel):
    job_id: str
    homepage_url: str
    options: CrawlOptions
    status: JobStatus
    stage: str
    message: str
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: Progress
    route: str | None = None
    failures: list[PageFailure] = Field(default_factory=list)
    stage_history: list[StageEvent] = Field(default_factory=list)
    pages: list[PageStatus] = Field(default_factory=list)
    graph: list[dict[str, Any]] = Field(default_factory=list)
    knowledgebase_filename: str | None = None
    revision_notes: list[str] = Field(default_factory=list)
    error: str | None = None


class CrawlStartResponse(BaseModel):
    job_id: str
    status: JobStatus
    status_url: str


class ReadinessComponent(BaseModel):
    name: str
    ready: bool
    detail: str
    latency_ms: int | None = None


class ReadinessReport(BaseModel):
    ready: bool
    components: list[ReadinessComponent]
    checked_at: datetime = Field(default_factory=utc_now)


class KnowledgebaseResponse(BaseModel):
    job_id: str
    filename: str
    markdown: str
    revision_notes: list[str] = Field(default_factory=list)


class HistoryResponse(BaseModel):
    jobs: list[JobSummary]
    total: int


class SettingsResponse(BaseModel):
    defaults: CrawlOptions
    respect_robots: bool
    saved: bool = False


class HealthResponse(BaseModel):
    status: str = "ok"
    app: str
    version: str
    started_at: datetime | None = None
    jobs_running: int = 0


class EstimateRequest(BaseModel):
    homepage_url: str

    @field_validator("homepage_url")
    @classmethod
    def valid_homepage(cls, value: str) -> str:
        return _validate_homepage(value)


class EstimateNode(BaseModel):
    id: str
    url: str
    title: str = ""
    depth: int
    sampled: bool = False
    failed: bool = False
    characters: int = 0
    estimated_tokens: int = 0
    out_links: int = 0


class EstimateEdge(BaseModel):
    source: str
    target: str


class ExtractionProfile(BaseModel):
    key: Literal["minimal", "medium", "full"]
    label: str
    description: str
    options: CrawlOptions
    pages: int
    estimated_tokens: int
    route: Literal["single_pass", "chunked", "nlp"]
    chunks: int = 0
    time_low_seconds: int
    time_high_seconds: int
    features: list[str] = Field(default_factory=list)


class SiteEstimateResponse(BaseModel):
    homepage_url: str
    sampled_pages: int
    failed_samples: int
    discovered_links: int
    sitemap_urls: int
    nodes: list[EstimateNode] = Field(default_factory=list)
    edges: list[EstimateEdge] = Field(default_factory=list)
    nodes_truncated: int = 0
    profiles: list[ExtractionProfile] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    duration_seconds: float = 0.0


class ProfilesResponse(BaseModel):
    profiles: list[ExtractionProfile] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
