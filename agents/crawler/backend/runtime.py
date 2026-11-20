"""Shared application runtime: warm-up, readiness, and job ownership."""

from __future__ import annotations

import importlib.metadata
import logging
import time
from datetime import datetime, timezone
from typing import Any

from backend import __version__
from backend.config import Settings, settings as default_settings
from backend.models.crawler_models import (
    CrawlOptions,
    CrawlStartRequest,
    JobRecord,
    ReadinessComponent,
    ReadinessReport,
)
from backend.services.crawler_service import Crawl4AIBackend, CrawlService
from backend.services.discovery_service import SitemapDiscovery
from backend.services.job_manager import CrawlJobManager
from backend.storage.crawl_storage import CrawlStorage

log = logging.getLogger(__name__)


class AppRuntime:
    """One process-wide instance, created by the FastAPI lifespan.

    Tests inject a fake crawler, which is why the concrete crawler is optional
    at construction time.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        crawler: Any | None = None,
        sitemap: Any | None = None,
        storage: CrawlStorage | None = None,
    ) -> None:
        self.settings = settings or default_settings
        self.storage = storage or CrawlStorage(self.settings)
        self.crawler = crawler
        self.sitemap = sitemap or SitemapDiscovery(
            user_agent=self.settings.crawler_user_agent,
            timeout=self.settings.request_timeout_seconds,
            max_urls=self.settings.max_sitemap_urls,
        )
        self.jobs = CrawlJobManager(self)
        self.started_at: datetime | None = None
        self._started = False
        self._crawler_started = False
        self._components: dict[str, ReadinessComponent] = {}

    # Lifecycle ------------------------------------------------------------
    async def startup(self, *, warmup: bool = True) -> None:
        if self._started:
            return
        self.settings.ensure_dirs()
        recovered = self.storage.recover_incomplete_jobs()
        if recovered:
            log.warning("recovered_stale_jobs count=%s", recovered)

        if self.crawler is None:
            self.crawler = Crawl4AIBackend(self.settings)

        crawl_result = await self._warm_crawler(warmup=warmup)

        storage_ok, storage_detail = self.storage.healthcheck()
        langgraph_ok, langgraph_detail = self._check_langgraph()

        crawl_ready, crawl_detail, crawl_latency = crawl_result

        playwright_ready = crawl_ready
        if getattr(self.crawler, "name", "") == "crawl4ai":
            playwright_detail = (
                "Chromium launched through Crawl4AI"
                if crawl_ready
                else "Browser unavailable; run `playwright install chromium`"
            )
        else:
            playwright_detail = "Not required by the injected crawler backend"

        components = [
            ReadinessComponent(
                name="configuration",
                ready=True,
                detail=(
                    "deterministic NLP synthesis · "
                    f"robots {'enforced' if self.settings.respect_robots else 'ignored'}"
                ),
            ),
            ReadinessComponent(name="storage", ready=storage_ok, detail=storage_detail),
            ReadinessComponent(
                name="crawl4ai",
                ready=crawl_ready,
                detail=crawl_detail,
                latency_ms=crawl_latency,
            ),
            ReadinessComponent(
                name="playwright",
                ready=playwright_ready,
                detail=playwright_detail,
            ),
            ReadinessComponent(
                name="langgraph",
                ready=langgraph_ok,
                detail=langgraph_detail,
            ),
        ]
        self._components = {component.name: component for component in components}
        self.started_at = datetime.now(timezone.utc)
        self._started = True
        ready = self.ready_for_jobs
        log.info(
            "Application startup checks completed",
            extra={
                "event": "runtime_ready",
                "status": "ready" if ready else "degraded",
                "components": {
                    name: component.ready
                    for name, component in self._components.items()
                },
            },
        )

    async def shutdown(self) -> None:
        await self.jobs.shutdown()
        if self.crawler is not None:
            try:
                await self.crawler.close()
            except Exception:
                log.exception("crawler_shutdown_failed")
        self._started = False
        self._crawler_started = False

    async def _warm_crawler(
        self, *, warmup: bool
    ) -> tuple[bool, str, int | None]:
        started = time.perf_counter()
        try:
            if not self._crawler_started and warmup:
                await self.crawler.start()
                self._crawler_started = True
            ready, detail = await self.crawler.health()
        except Exception as exc:
            ready, detail = False, f"{type(exc).__name__}: {exc}"
        latency = int((time.perf_counter() - started) * 1000)
        return ready, detail, latency if ready else None

    @staticmethod
    def _check_langgraph() -> tuple[bool, str]:
        try:
            from langgraph.checkpoint.memory import MemorySaver  # noqa: F401
            from langgraph.graph import StateGraph  # noqa: F401

            try:
                version = importlib.metadata.version("langgraph")
            except Exception:
                version = "unknown"
            return True, f"StateGraph + MemorySaver available (langgraph {version})"
        except Exception as exc:
            return False, f"LangGraph import failed: {type(exc).__name__}: {exc}"

    # Readiness ------------------------------------------------------------
    @property
    def ready_for_jobs(self) -> bool:
        return bool(self._started) and bool(self._components) and all(
            component.ready for component in self._components.values()
        )

    def readiness(self) -> ReadinessReport:
        return ReadinessReport(
            ready=self.ready_for_jobs,
            components=list(self._components.values()),
            checked_at=datetime.now(timezone.utc),
        )

    def unready_summary(self) -> str:
        if not self._started:
            return "The server is still starting up."
        failed = [
            component.name
            for component in self._components.values()
            if not component.ready
        ]
        return "Not ready: " + ", ".join(failed) if failed else "Not ready."

    @property
    def jobs_running(self) -> int:
        return self.jobs.running

    @property
    def version(self) -> str:
        return __version__

    # Jobs -----------------------------------------------------------------
    def new_crawl_service(self, homepage: str, options: CrawlOptions) -> CrawlService:
        if self.crawler is None:
            raise RuntimeError("Crawler backend has not been initialized")
        return CrawlService(self.crawler, self.settings, homepage, options)

    async def start_job(self, request: CrawlStartRequest) -> JobRecord:
        return await self.jobs.start(request)

    async def wait_for_job(self, job_id: str) -> JobRecord | None:
        return await self.jobs.wait(job_id)
