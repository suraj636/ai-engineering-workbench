"""FastAPI entrypoint for the agentic crawler.

Run from this folder:

    uvicorn main:app --host 0.0.0.0 --port 8000

The startup lifespan warms the Crawl4AI browser once, records component
readiness, and blocks new jobs until every component is ready. Content
synthesis is deterministic NLP; no model is loaded or called.
"""

from __future__ import annotations

import logging
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.api.crawler_routes import router as crawler_router
from backend.config import settings
from backend.runtime import AppRuntime

_ANSI = {
    "reset": "\x1b[0m",
    "dim": "\x1b[2m",
    "bold": "\x1b[1m",
    "red": "\x1b[31m",
    "green": "\x1b[32m",
    "yellow": "\x1b[33m",
    "blue": "\x1b[34m",
    "magenta": "\x1b[35m",
    "cyan": "\x1b[36m",
}

_STAGE_STYLE = {
    "fetch_homepage": ("FETCH", "cyan"),
    "discover_urls": ("DISCOVER", "blue"),
    "crawl_pages": ("CRAWL", "yellow"),
    "aggregate_content": ("AGGREGATE", "magenta"),
    "calculate_tokens": ("MEASURE", "cyan"),
    "synthesize_content": ("SYNTHESIS", "magenta"),
    "save_knowledgebase": ("SAVE", "green"),
    "completed": ("DONE", "green"),
    "failed": ("FAILED", "red"),
}


class TextLogFormatter(logging.Formatter):
    """Human-readable, colourised log lines with visual separation."""

    def __init__(self, *, color: bool | None = None) -> None:
        super().__init__()
        if color is None:
            color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        self.color = color

    def _c(self, tone: str, text: str) -> str:
        if not self.color:
            return text
        return f"{_ANSI[tone]}{text}{_ANSI['reset']}"

    def _tag(self, record: logging.LogRecord) -> tuple[str, str]:
        event = getattr(record, "event", "")
        stage = getattr(record, "stage", "")
        if event == "job_progress":
            return _STAGE_STYLE.get(stage, (stage.upper() or "STAGE", "cyan"))
        if event == "job_started":
            return "START", "bold"
        if event == "job_created":
            return "NEW JOB", "bold"
        if event == "job_finished":
            status = getattr(record, "status", "")
            return ("DONE", "green") if status == "completed" else ("FINISHED", "red")
        if event == "knowledgebase_saved":
            return "SAVED", "green"
        if event == "job_failed":
            return "FAILED", "red"
        if event == "runtime_ready":
            ok = getattr(record, "status", "") == "ready"
            return ("READY", "green") if ok else ("DEGRADED", "red")
        if event == "api_request":
            return "HTTP", "dim"
        if event == "job_note":
            return "NOTE", "yellow"
        if record.levelno >= logging.ERROR:
            return "ERROR", "red"
        if record.levelno >= logging.WARNING:
            return "WARN", "yellow"
        return "INFO", "dim"

    def _details(self, record: logging.LogRecord) -> str:
        event = getattr(record, "event", "")
        if event == "api_request":
            method = getattr(record, "method", "")
            path = getattr(record, "path", "")
            status = getattr(record, "status_code", "")
            duration = getattr(record, "duration_ms", None)
            suffix = f" · {duration}ms" if duration is not None else ""
            return f"  {method} {path} → {status}{suffix}"
        parts = []
        chars = getattr(record, "extracted_characters", None)
        if chars:
            parts.append(f"{chars:,} chars")
        tokens = getattr(record, "estimated_tokens", None)
        if tokens:
            parts.append(f"~{tokens:,} tokens")
        filename = getattr(record, "artifact_filename", None)
        if filename:
            parts.append(filename)
        if event == "runtime_ready":
            components = getattr(record, "components", None) or {}
            failed = [name for name, ok in components.items() if not ok]
            if failed:
                parts.append("failing: " + ", ".join(failed))
        return ("  · " + " · ".join(parts)) if parts else ""

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        tag, tone = self._tag(record)
        message = record.getMessage()
        line = (
            f"{self._c('dim', stamp)}  {self._c(tone, f'{tag:<11}')}"
            f"{message}{self._details(record)}"
        )
        event = getattr(record, "event", "")
        if event == "job_started":
            rule = self._c("dim", "─" * 78)
            line = f"\n{rule}\n{line}"
        if event == "job_finished":
            line = f"{line}\n{self._c('dim', '─' * 78)}"
        if record.exc_info:
            line = f"{line}\n{self.formatException(record.exc_info)}"
        return line



class JsonLogFormatter(logging.Formatter):
    """Compact machine-readable logs with selected structured context."""

    _FIELDS = (
        "event",
        "job_id",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "stage",
        "provider",
        "status",
        "components",
        "discovered",
        "crawled",
        "failed",
        "pending",
        "page_limit",
        "extracted_characters",
        "estimated_tokens",
        "route",
        "artifact_filename",
        "fallback_count",
        "fallback_examples",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, timezone.utc
            ).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in self._FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class ApiRequestLoggingMiddleware:
    """Log useful API requests, but omit successful status-poll noise."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.logger = logging.getLogger("backend.http")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        method = scope.get("method", "GET")
        status_code = 500
        started = time.perf_counter()

        async def capture_status(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, capture_status)
        finally:
            # Status and readiness polling is intentionally frequent. Keep
            # successful polls out of the log while retaining failures.
            quiet_poll = (
                path.endswith("/status")
                or path in {"/api/health", "/api/health/ready"}
            ) and status_code < 400
            if not quiet_poll:
                self.logger.info(
                    "API request completed",
                    extra={
                        "event": "api_request",
                        "method": method,
                        "path": path,
                        "status_code": status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )


def _configure_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    handler = logging.StreamHandler(stream=sys.stdout)
    if settings.log_format == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(TextLogFormatter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)

    # Uvicorn's default access line logs every UI status poll and uses a
    # separate format. API request middleware below replaces it with quieter
    # request events.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True

    # HTTP client INFO lines add noise; failures are logged with context.
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def create_app(runtime: AppRuntime | None = None) -> FastAPI:
    _configure_logging()
    runtime = runtime or AppRuntime()
    app_settings = runtime.settings
    app_settings.ensure_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await app.state.runtime.startup()
        try:
            yield
        finally:
            await app.state.runtime.shutdown()

    app = FastAPI(
        title=app_settings.app_name,
        description=app_settings.app_description,
        version=__version__,
        lifespan=lifespan,
    )
    app.state.runtime = runtime
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(ApiRequestLoggingMiddleware)
    app.include_router(crawler_router, prefix="/api")

    @app.middleware("http")
    async def fresh_frontend(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store, must-revalidate"
        return response

    @app.get("/health", include_in_schema=False)
    async def root_health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    # Static files are mounted last so /api and /health win the route match.
    app.mount(
        "/",
        StaticFiles(directory=str(app_settings.frontend_dir), html=True),
        name="frontend",
    )
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )
