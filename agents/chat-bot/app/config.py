"""All settings in one place, read from .env so secrets stay out of code."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Validated app settings; the single source of config truth."""
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Chat Bot"
    app_env: Literal["development", "test", "production"] = "development"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    frontend_dist_dir: Path = PROJECT_ROOT / "frontend" / "dist"

    store_backend: Literal["auto", "mongo", "memory"] = "auto"
    mongodb_uri: str = ""
    mongodb_db: str = "chatbot"
    mongodb_timeout_ms: int = Field(default=5000, ge=500, le=60000)

    llm_provider: Literal["auto", "groq", "mock"] = "auto"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    groq_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    groq_max_completion_tokens: int = Field(default=2048, ge=64, le=65536)
    groq_reasoning_effort: str = ""
    groq_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)

    search_enabled: Literal["auto", "on", "off"] = "auto"
    tavily_api_key: str = ""
    tavily_base_url: str = "https://api.tavily.com"
    search_depth: Literal["basic", "advanced", "fast", "ultra-fast"] = "basic"
    search_max_results: int = Field(default=5, ge=1, le=10)
    search_timeout_seconds: float = Field(default=15.0, ge=3.0, le=120.0)
    tool_max_steps: int = Field(default=3, ge=1, le=5)
    max_attachment_bytes: int = Field(default=5_000_000, ge=10_000, le=25_000_000)
    max_attachment_chars: int = Field(default=60_000, ge=1000, le=500_000)

    session_ttl_hours: int = Field(default=168, ge=1, le=24 * 365)
    session_cookie_name: str = "chatbot_session"
    cookie_secure: bool = False

    summary_message_threshold: int = Field(default=10, ge=2, le=100)
    summary_max_tokens: int = Field(default=700, ge=64, le=4096)
    global_summary_max_threads: int = Field(default=10, ge=1, le=50)
    recent_message_limit: int = Field(default=14, ge=2, le=100)
    context_token_budget: int = Field(default=8000, ge=1000, le=200000)
    max_message_chars: int = Field(default=8000, ge=100, le=50000)
    max_a2ui_payload_bytes: int = Field(default=65536, ge=1024, le=1048576)
    max_a2ui_components: int = Field(default=60, ge=5, le=200)
    max_a2ui_depth: int = Field(default=8, ge=2, le=20)
    default_page_size: int = Field(default=30, ge=1, le=100)
    max_page_size: int = Field(default=100, ge=1, le=200)

    rate_limit_enabled: bool = True
    rate_limit_signup_per_hour: int = Field(default=10, ge=1)
    rate_limit_signin_per_5_minutes: int = Field(default=20, ge=1)
    rate_limit_messages_per_minute: int = Field(default=30, ge=1)
    rate_limit_actions_per_minute: int = Field(default=30, ge=1)

    a2ui_catalog_id: str = "https://chat-bot.local/a2ui/catalog/v1"

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        """Make relative paths absolute after settings load."""
        if not self.frontend_dist_dir.is_absolute():
            self.frontend_dist_dir = (PROJECT_ROOT / self.frontend_dist_dir).resolve()
        if self.app_env == "production" and not self.cookie_secure:
            # Keep explicit env control, but default production cookies to Secure.
            pass
        return self

    @property
    def effective_cookie_secure(self) -> bool:
        """Cookies are Secure in production even if the flag was left off."""
        return bool(self.cookie_secure or self.app_env == "production")

    def resolved_store_backend(self) -> str:
        """Pick mongo when a URI exists, otherwise memory."""
        if self.store_backend == "auto":
            return "mongo" if self.mongodb_uri.strip() else "memory"
        return self.store_backend

    def resolved_provider(self) -> str:
        """Pick Groq when a key exists, otherwise the mock model."""
        if self.llm_provider == "auto":
            return "groq" if self.groq_api_key.strip() else "mock"
        return self.llm_provider

    def resolved_search(self) -> str:
        """Pick Tavily/mock search, or off when disabled or no key in live mode."""
        if self.search_enabled == "off":
            return "off"
        if self.resolved_provider() == "mock":
            return "mock"
        if self.tavily_api_key.strip():
            return "tavily"
        return "off"


@lru_cache
def get_settings() -> Settings:
    """Settings from app state (route dependency)."""
    return Settings()
