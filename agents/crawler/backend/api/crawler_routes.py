"""REST API for crawl jobs, results, readiness, and saved defaults."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from backend.models.crawler_models import (
    CrawlOptions,
    CrawlStartRequest,
    CrawlStartResponse,
    EstimateRequest,
    HealthResponse,
    HistoryResponse,
    JobStatus,
    JobStatusResponse,
    KnowledgebaseResponse,
    ProfilesResponse,
    ReadinessReport,
    SettingsResponse,
    SiteEstimateResponse,
)
from backend.services.estimate_service import EstimateError, estimate_site, static_profiles
from backend.services.job_manager import RuntimeNotReady
from backend.storage.crawl_storage import CrawlStorage

log = logging.getLogger(__name__)

router = APIRouter()


def _runtime(request: Request):
    return request.app.state.runtime


def _storage(request: Request) -> CrawlStorage:
    return _runtime(request).storage


def _get_job(request: Request, job_id: str):
    job = _storage(request).load_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    return job


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    runtime = _runtime(request)
    return HealthResponse(
        status="ok" if runtime.ready_for_jobs else "degraded",
        app=runtime.settings.app_name,
        version=runtime.version,
        started_at=runtime.started_at,
        jobs_running=runtime.jobs_running,
    )


@router.get("/health/ready", response_model=ReadinessReport)
async def readiness(request: Request) -> ReadinessReport:
    return _runtime(request).readiness()


@router.get("/crawl/profiles", response_model=ProfilesResponse)
async def crawl_profiles(request: Request) -> ProfilesResponse:
    return ProfilesResponse(
        profiles=static_profiles(_runtime(request)),
        notes=[
            "Times are upper bounds for the level's page cap; smaller sites finish sooner.",
            "No preview fetch is required — the site map builds live during the crawl.",
        ],
    )


@router.post("/crawl/estimate", response_model=SiteEstimateResponse)
async def estimate_crawl(request: Request, payload: EstimateRequest) -> SiteEstimateResponse:
    runtime = _runtime(request)
    if not runtime.ready_for_jobs:
        raise HTTPException(status_code=503, detail=runtime.unready_summary())
    try:
        estimate = await estimate_site(runtime, payload.homepage_url)
    except EstimateError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    log.info(
        "Site estimate completed",
        extra={
            "event": "site_estimated",
            "discovered": estimate.discovered_links,
            "duration_ms": round(estimate.duration_seconds * 1000),
        },
    )
    return estimate


@router.post("/crawl/start", response_model=CrawlStartResponse, status_code=202)
async def start_crawl(request: Request, payload: CrawlStartRequest) -> CrawlStartResponse:
    runtime = _runtime(request)
    if "options" not in payload.model_fields_set:
        defaults, _ = runtime.storage.load_defaults()
        payload = payload.model_copy(update={"options": defaults})
    try:
        job = await runtime.start_job(payload)
    except RuntimeNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    log.info(
        "Crawl job accepted",
        extra={"event": "job_accepted", "job_id": job.job_id},
    )
    return CrawlStartResponse(
        job_id=job.job_id,
        status=job.status,
        status_url=f"/api/crawl/{job.job_id}/status",
    )


@router.get("/crawl/history", response_model=HistoryResponse)
async def crawl_history(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    status: JobStatus | None = Query(default=None),
) -> HistoryResponse:
    jobs = _storage(request).list_jobs(limit=limit)
    if status is not None:
        jobs = [job for job in jobs if job.status == status]
    summaries = [_storage(request).summary(job) for job in jobs]
    return HistoryResponse(jobs=summaries, total=len(summaries))


@router.get("/crawl/{job_id}/status", response_model=JobStatusResponse)
async def crawl_status(request: Request, job_id: str) -> JobStatusResponse:
    job = _get_job(request, job_id)
    return _storage(request).status_response(job)


@router.get("/crawl/{job_id}/knowledgebase", response_model=KnowledgebaseResponse)
async def crawl_knowledgebase(request: Request, job_id: str) -> KnowledgebaseResponse:
    job = _get_job(request, job_id)
    markdown = _storage(request).read_knowledgebase(job)
    if markdown is None:
        raise HTTPException(
            status_code=409,
            detail="The knowledgebase is not ready for this job yet.",
        )
    return KnowledgebaseResponse(
        job_id=job.job_id,
        filename=job.knowledgebase_filename or "",
        markdown=markdown,
    )


@router.get("/crawl/{job_id}/download")
async def crawl_download(request: Request, job_id: str) -> FileResponse:
    job = _get_job(request, job_id)
    path = _storage(request).knowledgebase_path(job)
    if path is None:
        raise HTTPException(
            status_code=409,
            detail="The knowledgebase is not ready for this job yet.",
        )
    return FileResponse(
        path,
        media_type="text/markdown; charset=utf-8",
        filename=job.knowledgebase_filename or path.name,
    )


@router.get("/settings", response_model=SettingsResponse)
async def get_settings(request: Request) -> SettingsResponse:
    runtime = _runtime(request)
    defaults, saved = runtime.storage.load_defaults()
    return SettingsResponse(
        defaults=defaults,
        respect_robots=runtime.settings.respect_robots,
        saved=saved,
    )


@router.post("/settings", response_model=SettingsResponse)
async def save_settings(request: Request, defaults: CrawlOptions) -> SettingsResponse:
    runtime = _runtime(request)
    runtime.storage.save_defaults(defaults)
    return SettingsResponse(
        defaults=defaults,
        respect_robots=runtime.settings.respect_robots,
        saved=True,
    )
