"""Application settings for the agentic crawler.

Everything is resolved from the project directory, not the process cwd, so
``uvicorn main:app`` behaves the same from the repo root or this folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Sitewright"
    app_description: str = "Agentic website crawler and knowledgebase generator"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"
    log_format: Literal["text", "json"] = "text"

    # Crawler -------------------------------------------------------------
    crawler_user_agent: str = "SitewrightBot/1.0"
    respect_robots: bool = True
    discover_sitemaps: bool = False
    scan_full_page: bool = False
    render_settle_seconds: float = 0.1
    text_mode: bool = True
    bypass_cache: bool = False
    request_timeout_seconds: float = 30.0
    page_retries: int = 1
    crawl_delay_seconds: float = 0.1
    max_sitemap_urls: int = 200

    # Defaults exposed in the UI -----------------------------------------
    default_max_depth: int = 2
    default_max_pages: int = 400
    default_concurrency: int = 12
    default_batch_size: int = 50
    default_page_content_cap_chars: int = 0
    default_dynamic_content: bool = False

    # Runtime -------------------------------------------------------------
    data_dir: Path = PROJECT_DIR / "data"
    frontend_dir: Path = PROJECT_DIR / "frontend"
    inline_jobs: bool = False
    estimate_sample_pages: int = 8

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "crawl_jobs"

    @property
    def knowledgebases_dir(self) -> Path:
        return self.data_dir / "knowledgebases"

    @property
    def settings_path(self) -> Path:
        return self.data_dir / "settings.json"

    def crawl_defaults(self) -> dict[str, object]:
        """Defaults persisted by the settings page."""
        return {
            "max_depth": self.default_max_depth,
            "max_pages": self.default_max_pages,
            "concurrency": self.default_concurrency,
            "batch_size": self.default_batch_size,
            "page_content_cap_chars": self.default_page_content_cap_chars,
            "dynamic_content": self.default_dynamic_content,
            "discover_sitemaps": self.discover_sitemaps,
            "scan_full_page": self.scan_full_page,
        }

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.knowledgebases_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
