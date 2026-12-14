"""JSON job persistence and the single Markdown artifact per job."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from backend.config import Settings
from backend.models.crawler_models import (
    TERMINAL_STATUSES,
    CrawlOptions,
    JobRecord,
    JobStatus,
    JobStatusResponse,
    JobSummary,
    PageStatus,
    utc_now,
)

log = logging.getLogger(__name__)

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify_url(url: str) -> str:
    parsed = urlsplit(url)
    host = (parsed.hostname or "site").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.strip("/").replace("/", "-")
    raw = f"{host}-{path}" if path else host
    slug = _SLUG_RE.sub("-", raw.lower()).strip("-")
    return (slug or "site")[:70]


class CrawlStorage:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_dirs()

    # Jobs -----------------------------------------------------------------
    def job_path(self, job_id: str) -> Path | None:
        if not _SAFE_ID.fullmatch(job_id or ""):
            return None
        return self.settings.jobs_dir / f"{job_id}.json"

    def save_job(self, job: JobRecord) -> None:
        path = self.job_path(job.job_id)
        if path is None:
            raise ValueError(f"Unsafe job id: {job.job_id!r}")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        payload = job.model_dump(mode="json")
        # Page bodies are already in the Markdown artifact. Keeping 50k chars
        # per page in the job JSON made a 300-page run rewrite ~16 MB on every
        # stage update; metadata (including character counts) is enough for
        # history and status after the run.
        for page in payload.get("pages", []):
            page["text"] = ""
            page["markdown"] = ""
            page["links"] = []
            page["nav_sections"] = []
            page["dynamic_sections"] = []
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def load_job(self, job_id: str) -> JobRecord | None:
        path = self.job_path(job_id)
        if path is None or not path.exists():
            return None
        try:
            return JobRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception as exc:
            log.warning("job_load_failed job_id=%s error=%s", job_id, exc)
            return None

    def list_jobs(self, *, limit: int = 100) -> list[JobRecord]:
        jobs: list[JobRecord] = []
        for path in self.settings.jobs_dir.glob("*.json"):
            try:
                jobs.append(JobRecord.model_validate_json(path.read_text(encoding="utf-8")))
            except Exception as exc:
                log.warning("job_scan_skipped file=%s error=%s", path.name, exc)
        jobs.sort(key=lambda job: job.created_at, reverse=True)
        return jobs[: max(1, limit)]

    def recover_incomplete_jobs(self) -> int:
        """A restart cannot resume an in-process graph; make that explicit."""
        recovered = 0
        for job in self.list_jobs(limit=10_000):
            if job.status in TERMINAL_STATUSES:
                continue
            job.status = JobStatus.FAILED
            job.stage = "failed"
            job.message = "Interrupted by a server restart"
            job.error = "The server restarted while this job was running. Start a new crawl."
            job.finished_at = utc_now()
            job.updated_at = utc_now()
            self.save_job(job)
            recovered += 1
        return recovered

    @staticmethod
    def summary(job: JobRecord) -> JobSummary:
        return JobSummary(
            job_id=job.job_id,
            homepage_url=job.homepage_url,
            status=job.status,
            stage=job.stage,
            message=job.message,
            created_at=job.created_at,
            updated_at=job.updated_at,
            progress=job.progress,
            route=job.route,
            knowledgebase_filename=job.knowledgebase_filename,
            error=job.error,
        )

    @staticmethod
    def status_response(job: JobRecord) -> JobStatusResponse:
        pages: list[PageStatus] = []
        for page in job.pages:
            characters = page.characters or len(page.text or page.markdown)
            if page.error is not None:
                state = "failed"
            elif characters > 0:
                state = "crawled"
            else:
                state = "empty"
            pages.append(
                PageStatus(
                    url=page.url,
                    final_url=page.final_url,
                    title=page.title,
                    depth=page.depth,
                    status=state,
                    characters=characters,
                    error=page.error,
                )
            )
        return JobStatusResponse(
            job_id=job.job_id,
            homepage_url=job.homepage_url,
            options=job.options,
            status=job.status,
            stage=job.stage,
            message=job.message,
            created_at=job.created_at,
            updated_at=job.updated_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            progress=job.progress,
            route=job.route,
            failures=job.failures,
            stage_history=job.stage_history,
            pages=pages,
            graph=job.graph,
            knowledgebase_filename=job.knowledgebase_filename,
            revision_notes=job.revision_notes,
            error=job.error,
        )

    # Knowledgebase --------------------------------------------------------
    def knowledgebase_filename(self, job: JobRecord) -> str:
        if job.knowledgebase_filename:
            return job.knowledgebase_filename
        slug = slugify_url(job.homepage_url)
        return f"{slug}_{job.job_id[:8]}_knowledgebase.md"

    def save_knowledgebase(self, job: JobRecord, markdown: str) -> str:
        filename = self.knowledgebase_filename(job)
        path = self.settings.knowledgebases_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_text(markdown.rstrip() + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return filename

    def knowledgebase_path(self, job: JobRecord) -> Path | None:
        filename = job.knowledgebase_filename
        if not filename or "/" in filename or "\\" in filename:
            return None
        path = self.settings.knowledgebases_dir / filename
        return path if path.exists() else None

    def read_knowledgebase(self, job: JobRecord) -> str | None:
        path = self.knowledgebase_path(job)
        if path is None:
            return None
        return path.read_text(encoding="utf-8")

    # Settings -------------------------------------------------------------
    def load_defaults(self) -> tuple[CrawlOptions, bool]:
        base = CrawlOptions.model_validate(self.settings.crawl_defaults())
        path = self.settings.settings_path
        if not path.exists():
            return base, False
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            saved = payload.get("defaults", payload) if isinstance(payload, dict) else {}
            merged = {**base.model_dump(), **saved}
            return CrawlOptions.model_validate(merged), True
        except Exception as exc:
            log.warning("settings_load_failed error=%s", exc)
            return base, False

    def save_defaults(self, defaults: CrawlOptions) -> None:
        path = self.settings.settings_path
        payload = {"defaults": defaults.model_dump()}
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    # Health ---------------------------------------------------------------
    def healthcheck(self) -> tuple[bool, str]:
        try:
            self.settings.ensure_dirs()
            probe = self.settings.jobs_dir / f".write-test-{uuid.uuid4().hex}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True, f"writable ({self.settings.data_dir})"
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
