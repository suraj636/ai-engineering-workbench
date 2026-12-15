from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import Settings
from .memory import TAG_LABELS
from .scheduler import AlwaysOnScheduler
from .service import NeuralNotesService
from .utils import parse_iso

APP_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"


def _format_dt(value: str | None, settings: Settings) -> str:
    parsed = parse_iso(value)
    if not parsed:
        return "—"
    return parsed.astimezone(settings.tz).strftime("%d %b %Y, %H:%M")


def _short_time(value: str | None, settings: Settings) -> str:
    parsed = parse_iso(value)
    if not parsed:
        return "now"
    return parsed.astimezone(settings.tz).strftime("%d %b, %H:%M")


def create_app(
    settings: Settings | None = None,
    service: NeuralNotesService | None = None,
) -> FastAPI:
    settings = settings or Settings()
    templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
    templates.env.filters["format_dt"] = lambda value: _format_dt(value, settings)
    templates.env.filters["short_time"] = lambda value: _short_time(value, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owns_service = app.state.service is None
        if app.state.service is None:
            try:
                app.state.service = NeuralNotesService(app.state.settings)
            except Exception as exc:  # noqa: BLE001 - keep dashboard diagnosable
                app.state.startup_error = f"{type(exc).__name__}: {exc}"
                yield
                return
        scheduler = AlwaysOnScheduler(app.state.service, app.state.settings)
        app.state.scheduler = scheduler
        app.state.startup_error = None
        if app.state.settings.scheduler_enabled:
            scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()
            if owns_service:
                app.state.service.close()

    app = FastAPI(title="NeuralNotes", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.service = service
    app.state.scheduler = None
    app.state.startup_error = None
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _snapshot(request: Request) -> dict:
        desk_service: NeuralNotesService = request.app.state.service
        scheduler: AlwaysOnScheduler | None = request.app.state.scheduler
        return desk_service.status_snapshot(scheduler.status() if scheduler else {})

    def _unavailable(request: Request, error: str | None = None):
        context = {
            "request": request,
            "title": "NeuralNotes is not ready",
            "message": error or "The desk service has not started yet.",
        }
        return templates.TemplateResponse(request=request, name="error.html", context=context, status_code=503)

    @app.get("/health")
    def health(request: Request) -> JSONResponse:
        error = request.app.state.startup_error
        if error or request.app.state.service is None:
            return JSONResponse({"status": "degraded", "error": error or "service not ready"}, status_code=503)
        scheduler = request.app.state.scheduler
        return JSONResponse(
            {
                "status": "ok",
                "scheduler_running": bool(scheduler.running if scheduler else False),
            }
        )

    @app.get("/api/status")
    def api_status(request: Request):
        if request.app.state.startup_error or request.app.state.service is None:
            return JSONResponse(
                {"status": "error", "error": request.app.state.startup_error or "service not ready"},
                status_code=503,
            )
        return JSONResponse(_snapshot(request))

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        if request.app.state.startup_error or request.app.state.service is None:
            return _unavailable(request, request.app.state.startup_error)
        snapshot = _snapshot(request)
        memory = snapshot["memory"]
        context = {
            "request": request,
            "snapshot": snapshot,
            "scheduler": snapshot["scheduler"],
            "alerts_sources": snapshot["sources"]["alerts"],
            "digest_sources": snapshot["sources"]["digests"],
            "source_rows": {
                (row["group_name"], row["source_id"]): row for row in snapshot["source_rows"]
            },
            "emails": snapshot["emails"],
            "runs": snapshot["runs"],
            "memory": memory,
            "memory_notes": memory.get("recent_notes") or [],
            "memory_directives": memory.get("directives") or [],
            "discoveries": memory.get("discoveries") or [],
            "liked": memory.get("liked_articles") or [],
            "disliked": memory.get("disliked_articles") or [],
            "counts": snapshot["counts"],
            "tag_labels": TAG_LABELS,
            "goal": snapshot["goal"],
            "evals": snapshot["evals"],
            "traces": snapshot["traces"],
            "audit": snapshot["audit"],
            "schedule": snapshot["schedule"],
            "paused": snapshot["paused"],
        }
        return templates.TemplateResponse(request=request, name="dashboard.html", context=context)

    @app.get("/feedback/{token}", response_class=HTMLResponse)
    def feedback_page(request: Request, token: str):
        if request.app.state.startup_error or request.app.state.service is None:
            return _unavailable(request, request.app.state.startup_error)
        desk_service: NeuralNotesService = request.app.state.service
        email = desk_service.store.get_email_by_token(token)
        if not email:
            return templates.TemplateResponse(
                request=request,
                name="error.html",
                context={
                    "request": request,
                    "title": "Feedback link not found",
                    "message": "This feedback link is invalid or belongs to a different desk.",
                },
                status_code=404,
            )
        context = {
            "request": request,
            "email": email,
            "memory": desk_service.memory.snapshot(),
            "saved": request.query_params.get("saved") == "1",
            "tag_labels": TAG_LABELS,
            "article_meta": email.get("article_meta") or [],
        }
        return templates.TemplateResponse(request=request, name="feedback.html", context=context)

    @app.post("/feedback/{token}")
    async def feedback_submit(request: Request, token: str):
        if request.app.state.startup_error or request.app.state.service is None:
            return _unavailable(request, request.app.state.startup_error)
        desk_service: NeuralNotesService = request.app.state.service
        email = desk_service.store.get_email_by_token(token)
        if not email:
            return templates.TemplateResponse(
                request=request,
                name="error.html",
                context={
                    "request": request,
                    "title": "Feedback link not found",
                    "message": "This feedback link is invalid or belongs to a different desk.",
                },
                status_code=404,
            )
        form = await request.form()
        raw_tags = form.getlist("tags")
        tags = [str(tag) for tag in raw_tags if str(tag) in TAG_LABELS]
        note = str(form.get("note") or "")[:4000]
        items: list[tuple[str, str, str]] = []
        for index, meta in enumerate(email.get("article_meta") or []):
            sentiment = str(form.get(f"item_{index}") or "")
            if sentiment in {"more", "less"}:
                items.append((str(meta.get("url") or ""), str(meta.get("title") or "Untitled"), sentiment))
        if tags or note.strip() or items:
            desk_service.record_feedback(
                email_id=email["id"],
                token=token,
                tags=tags,
                note=note,
                items=items,
                surface="web",
            )
        return RedirectResponse(url=f"/feedback/{token}?saved=1#memory", status_code=303)

    @app.get("/api/traces")
    def api_traces(request: Request, limit: int = 50, kind: str | None = None):
        if request.app.state.startup_error or request.app.state.service is None:
            return JSONResponse({"status": "error", "error": "service not ready"}, status_code=503)
        safe_limit = max(1, min(limit, 200))
        return JSONResponse({"data": request.app.state.service.store.list_traces(limit=safe_limit, kind=kind)})

    @app.get("/api/evals")
    def api_evals(request: Request, limit: int = 50):
        if request.app.state.startup_error or request.app.state.service is None:
            return JSONResponse({"status": "error", "error": "service not ready"}, status_code=503)
        safe_limit = max(1, min(limit, 200))
        return JSONResponse({"data": request.app.state.service.store.list_evals(limit=safe_limit)})

    @app.get("/api/audit")
    def api_audit(request: Request, limit: int = 50):
        if request.app.state.startup_error or request.app.state.service is None:
            return JSONResponse({"status": "error", "error": "service not ready"}, status_code=503)
        safe_limit = max(1, min(limit, 200))
        return JSONResponse({"data": request.app.state.service.store.list_audit_events(limit=safe_limit)})

    @app.get("/emails/{token}", response_class=HTMLResponse)
    def email_preview(request: Request, token: str):
        if request.app.state.startup_error or request.app.state.service is None:
            return _unavailable(request, request.app.state.startup_error)
        email = request.app.state.service.store.get_email_by_token(token)
        if not email:
            return HTMLResponse("<h1>Email not found</h1>", status_code=404)
        return HTMLResponse(email["html_body"].replace("cid:neuralnotes-logo", "/static/neuralnotes-logo.png"))

    @app.get("/artifacts/{name}")
    def artifact(request: Request, name: str):
        if request.app.state.startup_error or request.app.state.service is None:
            return _unavailable(request, request.app.state.startup_error)
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or name.startswith("."):
            return HTMLResponse("Not found", status_code=404)
        settings_obj: Settings = request.app.state.settings
        path = (settings_obj.digests_dir / name).resolve()
        if path.parent != settings_obj.digests_dir.resolve() or not path.is_file():
            return HTMLResponse("Not found", status_code=404)
        return FileResponse(path)

    return app


app = create_app()
