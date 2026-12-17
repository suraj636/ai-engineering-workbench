"""Request/response shapes exchanged with the frontend."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignUpRequest(BaseModel):
    """Body for creating an account."""
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class SignInRequest(BaseModel):
    """Body for signing in."""
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Safe public view of a user (never the password hash)."""
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    name: str
    email: str
    created_at: datetime


class AuthResponse(BaseModel):
    """User plus CSRF token returned after login."""
    user: UserOut
    csrf_token: str


class ThreadCreateRequest(BaseModel):
    """Body for creating a thread."""
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=80)


class ThreadOut(BaseModel):
    """Thread as sent to the frontend, summary included."""
    model_config = ConfigDict(from_attributes=True)

    thread_id: str
    title: str
    summary: str = ""
    summary_version: int = 0
    summary_updated_at: datetime | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class ThreadListResponse(BaseModel):
    """One page of threads plus the next cursor."""
    items: list[ThreadOut]
    next_cursor: str | None = None


class MessageCreateRequest(BaseModel):
    """Body for sending a chat message."""
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=50000)
    request_id: str = Field(
        min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$"
    )
    attachment_id: str | None = Field(default=None, max_length=80)


class SourceOut(BaseModel):
    """One web source behind an assistant answer."""

    title: str
    url: str
    snippet: str = ""
    published_date: str | None = None
    score: float | None = None


class MessageOut(BaseModel):
    """Message as sent to the frontend."""
    model_config = ConfigDict(from_attributes=True)

    message_id: str
    thread_id: str
    role: str
    content: str | None = None
    parts: list[dict[str, Any]] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)
    sources: list[SourceOut] = Field(default_factory=list)
    ttft_ms: int | None = None
    feedback: str | None = None
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    model: str | None = None
    usage: dict[str, int] | None = None
    request_id: str | None = None
    error_code: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class MessageListResponse(BaseModel):
    """One page of messages plus the next cursor."""
    items: list[MessageOut]
    next_cursor: str | None = None


class ActionInput(BaseModel):
    """A validated card click coming back from the browser."""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    context: dict[str, Any] = Field(default_factory=dict)


class ActionRequest(BaseModel):
    """Body for submitting a card action."""
    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(min_length=1, max_length=80)
    request_id: str = Field(
        min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$"
    )
    action: ActionInput


class ActionResponse(BaseModel):
    """The user + assistant turn created by a card action."""
    user_message: MessageOut
    assistant_message: MessageOut
    summary_due: bool = False


class FeedbackRequest(BaseModel):
    """A thumb rating for one assistant message (null clears it)."""
    model_config = ConfigDict(extra="forbid")

    rating: str | None = Field(default=None, pattern="^(up|down)$")


class MemoryOut(BaseModel):
    """The user's global memory as shown in the memory panel."""

    global_summary: str = ""
    included_thread_ids: list[str] = Field(default_factory=list)
    summary_version: int = 0
    updated_at: datetime | None = None


class MemoryPatchRequest(BaseModel):
    """Replacement global summary from the memory panel."""
    model_config = ConfigDict(extra="forbid")

    global_summary: str = Field(max_length=5000)


class ThreadSummaryPatchRequest(BaseModel):
    """Replacement thread summary from the memory panel."""
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(max_length=5000)


class AlertCreateRequest(BaseModel):
    """Body for creating a saved search alert."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=300)
    location: str | None = Field(default=None, max_length=120)
    time_range: str = Field(default="week", pattern="^(day|week|month)$")


class AlertOut(BaseModel):
    """A saved search alert as sent to the frontend."""
    model_config = ConfigDict(from_attributes=True)

    alert_id: str
    query: str
    location: str | None = None
    time_range: str = "week"
    created_at: datetime
    last_checked_at: datetime | None = None
    last_new_count: int = 0


class AlertCheckResponse(BaseModel):
    """Result of checking one alert for fresh postings/results."""

    alert: AlertOut
    new_sources: list[SourceOut] = Field(default_factory=list)
    new_count: int = 0


class AttachmentOut(BaseModel):
    """An uploaded file's extracted-text summary."""

    attachment_id: str
    name: str
    char_count: int
    chunk_count: int = 0
    created_at: datetime


class GeneratedFilePreviewOut(BaseModel):
    """Structured preview data for one generated file in the artifact window."""

    file_id: str
    name: str
    mime_type: str = "application/octet-stream"
    size_bytes: int = 0
    kind: str = "text"
    title: str = ""
    sheet_name: str | None = None
    headers: list[Any] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    blocks: list[dict[str, str]] = Field(default_factory=list)
    content: str = ""


class StatsOut(BaseModel):
    """Aggregate usage numbers for the signed-in user."""

    message_count: int = 0
    assistant_count: int = 0
    thread_count: int = 0
    avg_ttft_ms: float | None = None
    tool_calls: int = 0
    searches: int = 0


class HealthResponse(BaseModel):
    """Tiny status report for /api/health."""
    status: str
    app: str
    store_backend: str
    llm_provider: str
    model: str
    search_provider: str = "off"
