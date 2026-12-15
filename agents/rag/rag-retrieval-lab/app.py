"""FastAPI server for the RAG Retrieval Lab."""
from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import config
from backend.engine import IndexNotReadyError, RAGEngine
from backend.samples import ensure_samples, list_samples, queries_for_document, sample_path

ENGINE: RAGEngine | None = None
STARTUP_ERROR: str | None = None
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
MAX_KEPT_JOBS = 40


@asynccontextmanager
async def lifespan(_: FastAPI):
    global ENGINE, STARTUP_ERROR
    ensure_samples(config.MAX_PAGES)
    try:
        ENGINE = RAGEngine()
    except Exception as exc:  # keep the API up with a visible error
        STARTUP_ERROR = f"{type(exc).__name__}: {exc}"
        print(f"Could not start the RAG engine: {STARTUP_ERROR}", flush=True)
    yield
    if ENGINE is not None:
        try:
            ENGINE.close()
        except Exception:
            pass


app = FastAPI(
    title="RAG Retrieval Lab",
    description="Local PDF ingestion, Qdrant dense vectors, BM25, RRF, and reranking.",
    version="1.0.0",
    lifespan=lifespan,
)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(
        default=config.TOP_K, ge=config.MIN_TOP_K, le=config.MAX_TOP_K
    )


def _require_engine() -> RAGEngine:
    if ENGINE is None:
        detail = STARTUP_ERROR or "The local models are still starting up."
        raise HTTPException(status_code=503, detail=detail)
    return ENGINE


def _job_snapshot(job_id: str) -> dict | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return json.loads(json.dumps(job)) if job is not None else None


def _run_ingest_job(job_id: str, filename: str, data: bytes) -> None:
    engine = ENGINE
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id]["status"] = "running"

    def progress(key: str, status: str, detail: str | None = None) -> None:
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if job is None:
                return
            for step in job["steps"]:
                if step["key"] == key:
                    step["status"] = status
                    if detail:
                        step["detail"] = detail
            job["current_step"] = key if status == "active" else job.get("current_step")

    try:
        if engine is None:
            raise RuntimeError("The RAG engine is not ready.")
        document = engine.ingest_pdf(filename, data, progress)
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if job is not None:
                job["status"] = "done"
                job["result"] = document
                job["current_step"] = None
    except Exception as exc:
        message = str(exc) or type(exc).__name__
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if job is not None:
                job["status"] = "error"
                job["error"] = message
                current = job.get("current_step")
                for step in job["steps"]:
                    if step["key"] == current and step["status"] == "active":
                        step["status"] = "error"
                job["current_step"] = None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "engine_ready": ENGINE is not None}


@app.get("/api/status")
def api_status() -> dict:
    engine = _require_engine()
    data = {"ready": True, **engine.status()}
    document = data.get("document") or {}
    data["suggested_queries"] = queries_for_document(document.get("filename", ""))
    return data


@app.get("/api/samples")
def api_samples() -> dict:
    return {"samples": list_samples(), "max_pages": config.MAX_PAGES}


@app.get("/api/chunks")
def api_chunks(limit: int = 300) -> dict:
    engine = _require_engine()
    return engine.chunks(max(1, min(500, limit)))


@app.get("/api/samples/{sample_id}")
def api_sample(sample_id: str) -> FileResponse:
    path = sample_path(sample_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Starter paper not available.")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)) -> dict:
    _require_engine()
    original = Path(file.filename or "document.pdf").name[:180] or "document.pdf"
    if not original.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a .pdf file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF is larger than the {config.MAX_UPLOAD_MB} MB upload limit.",
        )

    job_id = uuid.uuid4().hex
    job = {
        "id": job_id,
        "status": "queued",
        "filename": original,
        "steps": config.pipeline_steps(),
        "current_step": None,
        "error": None,
        "result": None,
        "created_at": time.time(),
    }
    with JOBS_LOCK:
        JOBS[job_id] = job
        if len(JOBS) > MAX_KEPT_JOBS:
            oldest = sorted(
                JOBS.values(), key=lambda item: item.get("created_at", 0)
            )[: len(JOBS) - MAX_KEPT_JOBS]
            for item in oldest:
                JOBS.pop(item["id"], None)

    threading.Thread(
        target=_run_ingest_job,
        args=(job_id, original, data),
        daemon=True,
        name=f"ingest-{job_id[:8]}",
    ).start()
    return _job_snapshot(job_id) or {}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str) -> dict:
    job = _job_snapshot(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingest job not found.")
    return job


@app.post("/api/query")
def api_query(payload: QueryRequest) -> dict:
    engine = _require_engine()
    try:
        return engine.query(payload.query, payload.top_k)
    except IndexNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Search failed: {exc}") from exc


app.mount(
    "/static",
    StaticFiles(directory=str(config.FRONTEND_DIR)),
    name="static",
)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(config.FRONTEND_DIR / "index.html")


@app.get("/favicon.svg", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(config.FRONTEND_DIR / "favicon.svg")
