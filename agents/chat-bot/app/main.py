"""Assembles the FastAPI app and serves the built frontend."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, get_settings
from .llm import LLMClient, create_llm
from .memory import SummaryService
from .routes import router
from .search import SearchClient, create_search_client
from .tools import ToolClients, create_tool_clients
from .security import RateLimiter
from .services import ChatService
from .store import MemoryStore, MongoStore, Store
from .utils import utc_now

logger = logging.getLogger("chatbot")


def _configure_logging() -> None:
    """Set up basic logging once at startup."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )


def _build_store(settings: Settings) -> tuple[Store, str]:
    """Choose Mongo or memory store from settings."""
    backend = settings.resolved_store_backend()
    if backend == "mongo":
        if not settings.mongodb_uri.strip():
            raise RuntimeError("MONGODB_URI is required when STORE_BACKEND=mongo")
        return (
            MongoStore(
                settings.mongodb_uri.strip(),
                settings.mongodb_db,
                settings.mongodb_timeout_ms,
            ),
            "mongo",
        )
    return MemoryStore(), "memory"


_SEARCH_UNSET: Any = object()


def create_app(
    settings: Settings | None = None,
    *,
    store: Store | None = None,
    llm: LLMClient | None = None,
    search_client: SearchClient | None = _SEARCH_UNSET,  # type: ignore[assignment]
    tool_clients: ToolClients | None = _SEARCH_UNSET,  # type: ignore[assignment]
) -> FastAPI:
    """Build and wire the FastAPI application."""
    _configure_logging()
    settings = settings or get_settings()
    store_instance, store_backend_name = (
        (store, "custom") if store is not None else _build_store(settings)
    )
    llm_instance = llm or create_llm(settings)
    search_instance = (
        create_search_client(settings) if search_client is _SEARCH_UNSET else search_client
    )
    tool_instance = (
        create_tool_clients(settings) if tool_clients is _SEARCH_UNSET else tool_clients
    )
    rate_limiter = RateLimiter()
    active_threads: set[str] = set()
    summary_service = SummaryService(settings, store_instance, llm_instance)
    chat_service = ChatService(
        settings,
        store_instance,
        llm_instance,
        summary_service,
        active_threads,
        search_client=search_instance,
        tool_clients=tool_instance,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """On startup: connect + indexes + cleanup stale streams."""
        await store_instance.connect()
        await store_instance.ensure_indexes()
        stale = await store_instance.fail_stale_generations(utc_now())
        if stale:
            logger.info("marked_stale_generations count=%s", stale)
        logger.info(
            "chatbot_started store=%s provider=%s model=%s search=%s",
            store_backend_name,
            getattr(llm_instance, "provider_name", "unknown"),
            getattr(llm_instance, "model", "unknown"),
            getattr(search_instance, "provider_name", "off") if search_instance else "off",
        )
        try:
            yield
        finally:
            await store_instance.close()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = store_instance
    app.state.store_backend_name = store_backend_name
    app.state.llm = llm_instance
    app.state.search_client = search_instance
    app.state.tool_clients = tool_instance
    app.state.rate_limiter = rate_limiter
    app.state.active_threads = active_threads
    app.state.summary_service = summary_service
    app.state.chat_service = chat_service

    @app.middleware("http")
    async def request_middleware(request: Request, call_next: Any) -> Any:
        """Attach request ids, security headers, and request logs."""
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - return safe error and log category
            logger.exception(
                "unhandled_error request_id=%s method=%s path=%s",
                request_id,
                request.method,
                request.url.path,
            )
            response = JSONResponse(
                status_code=500, content={"detail": "Internal server error."}
            )
        duration_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        if not request.url.path.startswith("/api"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
                "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            )
        if request.url.path.startswith("/api"):
            logger.info(
                "request request_id=%s method=%s path=%s status=%s duration_ms=%s",
                request_id,
                request.method,
                request.url.path,
                getattr(response, "status_code", 0),
                duration_ms,
            )
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        """Render errors as clean {detail} JSON."""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=dict(exc.headers or {}),
        )

    app.include_router(router)

    dist_dir = Path(settings.frontend_dist_dir)
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    async def serve_index() -> Any:
        """Serve the built SPA entry page at /."""
        index_file = dist_dir / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return JSONResponse(
            {
                "message": "Chat Bot API is running. Build the frontend with "
                "`npm run build` inside `frontend/`, or run `npm run dev` there."
            }
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_file(full_path: str) -> Any:
        """Serve static files / SPA fallback for client routes."""
        if full_path.startswith("api") or full_path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="Not found")
        if dist_dir.is_dir():
            root = dist_dir.resolve()
            candidate = (root / full_path).resolve()
            if (
                candidate == root
                or root in candidate.parents
            ) and candidate.is_file():
                return FileResponse(candidate)
            index_file = root / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
        raise HTTPException(status_code=404, detail="Not found")

    return app


app = create_app()
