"""Job lifecycle: start a graph run and persist each stage."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import TYPE_CHECKING

from backend.models.crawler_models import (
    TERMINAL_STATUSES,
    CrawlStartRequest,
    JobRecord,
    JobStatus,
    utc_now,
)
from backend.services.url_registry import normalize_url

if TYPE_CHECKING:
    from backend.runtime import AppRuntime

log = logging.getLogger(__name__)


class RuntimeNotReady(RuntimeError):
    pass


class CrawlJobManager:
    def __init__(self, runtime: "AppRuntime") -> None:
        self.runtime = runtime
        self._tasks: dict[str, asyncio.Task[None]] = {}

    @property
    def running(self) -> int:
        return len(self._tasks)

    async def start(self, request: CrawlStartRequest) -> JobRecord:
        if not self.runtime.ready_for_jobs:
            raise RuntimeNotReady(self.runtime.unready_summary())
        homepage = normalize_url(request.homepage_url) or request.homepage_url
        job = JobRecord(
            job_id=uuid.uuid4().hex,
            homepage_url=homepage,
            options=request.options,
        )
        self.runtime.storage.save_job(job)
        log.info(
            "Crawl job created",
            extra={"event": "job_created", "job_id": job.job_id},
        )

        if self.runtime.settings.inline_jobs:
            await self._execute(job)
            return job

        task = asyncio.create_task(self._execute(job), name=f"crawl-{job.job_id}")
        self._tasks[job.job_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job.job_id, None))
        return job

    async def _execute(self, job: JobRecord) -> None:
        from backend.agents.crawler_graph import build_crawler_graph

        job.status = JobStatus.RUNNING
        job.message = "Starting crawl"
        job.started_at = utc_now()
        job.updated_at = utc_now()
        self.runtime.storage.save_job(job)
        log.info(
            "Crawl job execution started",
            extra={"event": "job_started", "job_id": job.job_id},
        )

        try:
            graph = build_crawler_graph(self.runtime, job)
            initial_state = {
                "job_id": job.job_id,
                "homepage_url": job.homepage_url,
                "options": job.options.model_dump(),
                "registry": {},
                "pages": [],
                "failures": [],
                "revision_notes": [],
            }
            config = {
                "configurable": {"thread_id": job.job_id},
                "recursion_limit": max(100, job.options.max_pages * 2 + 60),
            }
            await graph.ainvoke(initial_state, config=config)
        except asyncio.CancelledError:
            job.status = JobStatus.FAILED
            job.stage = "failed"
            job.message = "Cancelled during server shutdown"
            job.error = "The job was cancelled."
            job.finished_at = utc_now()
            self.runtime.storage.save_job(job)
            raise
        except Exception as exc:
            log.exception(
                "Crawl job failed",
                extra={"event": "job_failed", "job_id": job.job_id},
            )
            job.status = JobStatus.FAILED
            job.stage = "failed"
            job.message = "Crawl failed"
            job.error = f"{type(exc).__name__}: {exc}"
            job.finished_at = utc_now()
        finally:
            job.updated_at = utc_now()
            if job.status not in TERMINAL_STATUSES:
                job.status = JobStatus.COMPLETED if job.knowledgebase_filename else JobStatus.FAILED
                job.finished_at = job.finished_at or utc_now()
            self.runtime.storage.save_job(job)
            log.info(
                "Crawl job execution finished",
                extra={
                    "event": "job_finished",
                    "job_id": job.job_id,
                    "status": job.status.value,
                    "stage": job.stage,
                    "artifact_filename": job.knowledgebase_filename,
                },
            )

    async def wait(self, job_id: str) -> JobRecord | None:
        task = self._tasks.get(job_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        return self.runtime.storage.load_job(job_id)

    async def shutdown(self) -> None:
        if not self._tasks:
            return
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
