from __future__ import annotations

import shutil
from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class SourceConfig(BaseModel):
    id: str
    name: str
    url: str | None = None
    pages: list[str] = Field(default_factory=list)
    feed_url: str | None = None
    link_selector: str | None = None
    title_selector: str | None = None
    include_regex: str | None = None
    exclude_regex: str | None = None
    max_items: int = Field(default=25, ge=1, le=200)


class SourcesConfig(BaseModel):
    alerts: list[SourceConfig] = Field(default_factory=list)
    digests: list[SourceConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_sources(self) -> "SourcesConfig":
        seen: set[str] = set()
        for source in [*self.alerts, *self.digests]:
            if source.id in seen:
                raise ValueError(f"duplicate source id: {source.id}")
            seen.add(source.id)
            if not source.url and not source.feed_url and not source.pages:
                raise ValueError(f"source {source.id} needs url, pages, or feed_url")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    data_dir: Path = PROJECT_ROOT / "data"
    sources_file: Path = PROJECT_ROOT / "config" / "sources.yaml"
    note_style_file: Path = PROJECT_ROOT / "config" / "note_style.md"
    policy_file: Path = PROJECT_ROOT / "config" / "policy.yaml"
    goal_file: Path = PROJECT_ROOT / "config" / "goal.yaml"
    seed_memory_file: Path = PROJECT_ROOT / "config" / "seed_memory.md"

    timezone: str = "Asia/Kolkata"
    alerts_poll_minutes: int = Field(default=15, ge=1, le=1440)
    digest_time: str = "23:00"
    heartbeat_minutes: int = Field(default=30, ge=5, le=1440)
    dream_time: str = "03:00"
    baseline_on_first_poll: bool = True
    digest_lookback_hours: int = Field(default=24, ge=1, le=24 * 30)
    digest_min_articles: int = Field(default=6, ge=1, le=50)
    digest_max_articles: int = Field(default=10, ge=1, le=200)
    digest_include_alerts: bool = True
    max_article_chars: int = Field(default=18000, ge=1000, le=200000)
    alert_max_new_per_poll: int = Field(default=10, ge=1, le=100)
    fetch_timeout_seconds: float = Field(default=30.0, ge=5.0, le=300.0)

    llm_provider: Literal[
        "auto", "opencode_go", "local_opencode", "openai", "anthropic", "mock"
    ] = "auto"
    local_opencode_command: str = "opencode"
    llm_timeout_seconds: float = Field(default=180.0, ge=5.0, le=900.0)

    opencode_api_key: str | None = None
    opencode_base_url: str = "https://opencode.ai/inference/go/openai/v1"
    opencode_model: str = "deepseek-v4.1-flash"
    opencode_alert_model: str | None = None
    opencode_digest_model: str | None = None

    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4.1-mini"
    openai_alert_model: str | None = None
    openai_digest_model: str | None = None

    anthropic_api_key: str | None = None
    anthropic_base_url: str | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_alert_model: str | None = None
    anthropic_digest_model: str | None = None
    anthropic_max_tokens: int = Field(default=8192, ge=256, le=64000)

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, value: str) -> str:
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized == "claude":
                return "anthropic"
            return normalized
        return value

    email_mode: Literal["auto", "smtp", "dry_run"] = "auto"
    reader_name: str = "there"
    email_to: str = ""
    email_from: str = "NeuralNotes <briefing@neuralnotes.ai>"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False

    feedback_base_url: str = "http://127.0.0.1:8010"
    host: str = "127.0.0.1"
    port: int = Field(default=8010, ge=1, le=65535)
    scheduler_enabled: bool = True
    scheduler_tick_seconds: float = Field(default=30.0, ge=1.0, le=3600.0)

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        try:
            ZoneInfo(self.timezone)
        except Exception as exc:  # noqa: BLE001 - re-raise with a useful message
            raise ValueError(f"unknown timezone: {self.timezone}") from exc
        try:
            time.fromisoformat(self.digest_time)
        except ValueError as exc:
            raise ValueError("DIGEST_TIME must be HH:MM (24-hour)") from exc
        try:
            time.fromisoformat(self.dream_time)
        except ValueError as exc:
            raise ValueError("DREAM_TIME must be HH:MM (24-hour)") from exc
        if self.digest_max_articles < self.digest_min_articles:
            raise ValueError("DIGEST_MAX_ARTICLES must be >= DIGEST_MIN_ARTICLES")
        for attr in (
            "data_dir",
            "sources_file",
            "note_style_file",
            "policy_file",
            "goal_file",
            "seed_memory_file",
        ):
            value = getattr(self, attr)
            if not value.is_absolute():
                setattr(self, attr, (PROJECT_ROOT / value).resolve())
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def digest_time_value(self) -> time:
        return time.fromisoformat(self.digest_time)

    @property
    def dream_time_value(self) -> time:
        return time.fromisoformat(self.dream_time)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "neuralnotes.db"

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    @property
    def outbox_dir(self) -> Path:
        return self.data_dir / "outbox"

    @property
    def digests_dir(self) -> Path:
        return self.data_dir / "digests"

    def resolved_provider(self) -> str:
        """Return the provider name that will actually be used."""
        if self.llm_provider != "auto":
            return self.llm_provider
        if self.opencode_api_key:
            return "opencode_go"
        if self.openai_api_key:
            return "openai"
        if self.anthropic_api_key:
            return "anthropic"
        if shutil.which(self.local_opencode_command):
            return "local_opencode"
        return "unconfigured"

    def _models_for_provider(self, provider: str) -> tuple[str, str]:
        if provider in {"opencode_go", "local_opencode", "unconfigured"}:
            return (
                self.opencode_alert_model or self.opencode_model,
                self.opencode_digest_model or self.opencode_model,
            )
        if provider == "openai":
            return (
                self.openai_alert_model or self.openai_model,
                self.openai_digest_model or self.openai_model,
            )
        if provider == "anthropic":
            return (
                self.anthropic_alert_model or self.anthropic_model,
                self.anthropic_digest_model or self.anthropic_model,
            )
        return ("mock", "mock")

    @property
    def active_provider(self) -> str:
        return self.resolved_provider()

    @property
    def active_model(self) -> str:
        return self.digest_model

    @property
    def alert_model(self) -> str:
        return self._models_for_provider(self.resolved_provider())[0]

    @property
    def digest_model(self) -> str:
        return self._models_for_provider(self.resolved_provider())[1]


def load_sources(path: Path) -> SourcesConfig:
    with Path(path).open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return SourcesConfig.model_validate(data)
