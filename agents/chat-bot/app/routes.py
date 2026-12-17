"""HTTP layer: auth, threads, streaming chat, and card actions."""
from __future__ import annotations

import asyncio
import hmac
import io
import logging
import re
from datetime import timedelta
from urllib.parse import quote
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from .a2ui import A2UIValidationError, validate_action_request
from .config import Settings
from .documents import preview_stored_file
from .llm import collect_stream
from .models import (
    ActionRequest,
    ActionResponse,
    AlertCheckResponse,
    AlertCreateRequest,
    AlertOut,
    AttachmentOut,
    AuthResponse,
    FeedbackRequest,
    GeneratedFilePreviewOut,
    HealthResponse,
    MemoryOut,
    MemoryPatchRequest,
    MessageCreateRequest,
    MessageListResponse,
    MessageOut,
    SignInRequest,
    SignUpRequest,
    SourceOut,
    StatsOut,
    ThreadCreateRequest,
    ThreadListResponse,
    ThreadOut,
    ThreadSummaryPatchRequest,
    UserOut,
)
from .security import (
    RateLimiter,
    hash_password,
    hash_session_token,
    new_id,
    new_session,
    normalize_email,
    session_is_valid,
    verify_dummy_password,
    verify_password,
)
from .services import (
    ChatService,
    ServiceError,
    action_display_text,
    derive_title,
    finalize_parts,
)
from .store import DuplicateKeyError, Store
from .utils import decode_cursor, encode_cursor, ensure_utc, utc_now

logger = logging.getLogger("chatbot.routes")

router = APIRouter(prefix="/api")
SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def get_settings(request: Request) -> Settings:
    """Settings from app state (route dependency)."""
    return request.app.state.settings


def get_store(request: Request) -> Store:
    """Store from app state (route dependency)."""
    return request.app.state.store


def get_llm(request: Request) -> Any:
    """Model client from app state (route dependency)."""
    return request.app.state.llm


def get_chat_service(request: Request) -> ChatService:
    """Chat service from app state (route dependency)."""
    return request.app.state.chat_service


def get_rate_limiter(request: Request) -> RateLimiter:
    """Rate limiter from app state (route dependency)."""
    return request.app.state.rate_limiter


def client_ip(request: Request) -> str:
    """Caller IP used as the rate-limit key."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def set_session_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    """Set the HTTP-only session cookie on a response."""
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Remove the session cookie on sign-out."""
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
    )


def user_out(user: dict[str, Any]) -> UserOut:
    """Convert a stored user dict to the safe API shape."""
    return UserOut(
        user_id=user["user_id"],
        name=user.get("name") or "User",
        email=user["email"],
        created_at=user["created_at"],
    )


async def next_message_times(
    store: Store, thread_id: str, user_id: str
) -> tuple[Any, Any]:
    """Return strictly increasing (user_created_at, assistant_created_at) timestamps."""
    latest = await store.list_messages_latest(thread_id, user_id, 1)
    now = utc_now()
    if latest:
        floor = ensure_utc(latest[0]["created_at"]) + timedelta(microseconds=1)
        if floor > now:
            now = floor
    return now, now + timedelta(microseconds=1)


async def get_session_context(
    request: Request,
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Resolve cookie -> session -> user, or reject with 401."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    token_hash = hash_session_token(raw_token)
    session = await store.get_session(token_hash)
    if session is None or not session_is_valid(session):
        if session is not None:
            await store.delete_session(token_hash)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired"
        )
    user = await store.get_user_by_id(session["user_id"])
    if user is None or user.get("status") != "active":
        await store.delete_session(token_hash)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired"
        )
    return {"session": session, "user": user, "raw_token": raw_token}


def require_user(ctx: dict[str, Any] = Depends(get_session_context)) -> dict[str, Any]:
    """Dependency that hands routes the logged-in user."""
    return ctx["user"]


async def require_csrf(
    ctx: dict[str, Any] = Depends(get_session_context),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> None:
    """Reject state-changing requests without a matching CSRF token."""
    expected = str(ctx["session"].get("csrf_token") or "")
    if not x_csrf_token or not expected or not hmac.compare_digest(x_csrf_token, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token",
        )


async def check_rate_limit(
    request: Request,
    *,
    key: str,
    limit: int,
    window_seconds: float,
    detail: str,
) -> None:
    """Enforce a limit, returning 429 + Retry-After when exceeded."""
    settings: Settings = request.app.state.settings
    if not settings.rate_limit_enabled:
        return
    limiter: RateLimiter = request.app.state.rate_limiter
    allowed = await limiter.allow(key, limit, window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(int(window_seconds))},
        )


def page_params(
    settings: Settings, limit: int | None, cursor: str | None
) -> tuple[int, tuple[Any, str] | None]:
    """Clamp page size and decode the cursor, or 400 on a bad cursor."""
    page_limit = min(limit or settings.default_page_size, settings.max_page_size)
    decoded = None
    if cursor:
        try:
            decoded = decode_cursor(cursor)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
    return page_limit, decoded


def _extract_attachment_text(filename: str, raw: bytes, max_chars: int) -> str:
    """Extract readable text from an uploaded pdf/txt/md/csv file."""
    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # noqa: BLE001 - bad/corrupt pdf
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Could not read that PDF file.",
            ) from exc
    elif lower_name.endswith((".txt", ".md", ".markdown", ".csv", ".log")):
        text = raw.decode("utf-8", errors="replace")
    else:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Upload a PDF, TXT, MD, or CSV file.",
        )
    text = text.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No readable text could be extracted from that file.",
        )
    if len(text) > max_chars:
        text = text[:max_chars] + "\n[File text truncated]"
    return text


def _chunk_text(text: str, *, size: int = 900, overlap: int = 150) -> list[str]:
    """Split extracted text into overlapping chunks for later retrieval."""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def _retrieve_chunks(
    attachments: list[dict[str, Any]], query: str, *, limit: int = 3
) -> list[str]:
    """Pick the chunks whose keywords best match the current question."""
    tokens = {token for token in re.findall(r"[a-z0-9]{3,}", query.lower())}
    if not tokens:
        return []
    scored: list[tuple[int, str]] = []
    for attachment in attachments:
        for chunk in attachment.get("chunks") or []:
            lowered = str(chunk).lower()
            score = sum(1 for token in tokens if token in lowered)
            if score:
                scored.append((score, str(chunk)))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _score, chunk in scored[:limit]]


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Report store/model status for quick sanity checks."""
    settings: Settings = request.app.state.settings
    llm = request.app.state.llm
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        store_backend=request.app.state.store_backend_name,
        llm_provider=getattr(llm, "provider_name", "unknown"),
        model=getattr(llm, "model", "unknown"),
        search_provider=getattr(
            getattr(request.app.state, "search_client", None), "provider_name", "off"
        )
        or "off",
    )


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


@router.post(
    "/auth/sign-up",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def sign_up(
    body: SignUpRequest,
    request: Request,
    response: Response,
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    """Create an account, hash the password, and start a session."""
    await check_rate_limit(
        request,
        key=f"signup:{client_ip(request)}",
        limit=settings.rate_limit_signup_per_hour,
        window_seconds=3600,
        detail="Too many sign-up attempts. Try again later.",
    )
    email = normalize_email(str(body.email))
    password = body.password
    name = (body.name or "").strip()[:80]
    if not name:
        local = email.split("@", 1)[0]
        name = (local.replace(".", " ").replace("_", " ").strip().title() or "User")[:80]
    now = utc_now()
    user = {
        "user_id": new_id("usr"),
        "email": email,
        "name": name,
        "password_hash": hash_password(password),
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    try:
        await store.create_user(user)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    raw_token, session_doc = new_session(user["user_id"], settings.session_ttl_hours)
    await store.create_session(session_doc)
    set_session_cookie(response, raw_token, settings)
    return AuthResponse(user=user_out(user), csrf_token=session_doc["csrf_token"])


@router.post("/auth/sign-in", response_model=AuthResponse)
async def sign_in(
    body: SignInRequest,
    request: Request,
    response: Response,
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    """Verify credentials (timing-safe) and start a session."""
    email = normalize_email(str(body.email))
    await check_rate_limit(
        request,
        key=f"signin:{client_ip(request)}:{email}",
        limit=settings.rate_limit_signin_per_5_minutes,
        window_seconds=300,
        detail="Too many sign-in attempts. Try again in a few minutes.",
    )
    user = await store.get_user_by_email(email)
    if user is None or user.get("status") != "active":
        verify_dummy_password(body.password)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not verify_password(body.password, str(user.get("password_hash") or "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    raw_token, session_doc = new_session(user["user_id"], settings.session_ttl_hours)
    await store.create_session(session_doc)
    set_session_cookie(response, raw_token, settings)
    return AuthResponse(user=user_out(user), csrf_token=session_doc["csrf_token"])


@router.post("/auth/sign-out")
async def sign_out(
    request: Request,
    response: Response,
    ctx: dict[str, Any] = Depends(get_session_context),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Revoke the current session and clear the cookie."""
    await store.delete_session(ctx["session"]["token_hash"])
    clear_session_cookie(response, settings)
    return {"ok": True}


@router.get("/auth/me", response_model=AuthResponse)
async def me(ctx: dict[str, Any] = Depends(get_session_context)) -> AuthResponse:
    """Return the logged-in user and their CSRF token."""
    return AuthResponse(
        user=user_out(ctx["user"]),
        csrf_token=ctx["session"]["csrf_token"],
    )


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------


@router.get("/threads", response_model=ThreadListResponse)
async def list_threads(
    cursor: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1),
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ThreadListResponse:
    """Page through the current user's threads, newest first."""
    page_limit, decoded = page_params(settings, limit, cursor)
    items = await store.list_threads(user["user_id"], page_limit + 1, decoded)
    has_more = len(items) > page_limit
    page = items[:page_limit]
    next_cursor = (
        encode_cursor(ensure_utc(page[-1]["updated_at"]), page[-1]["thread_id"])
        if has_more and page
        else None
    )
    return ThreadListResponse(
        items=[ThreadOut.model_validate(item) for item in page],
        next_cursor=next_cursor,
    )


@router.post(
    "/threads",
    response_model=ThreadOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_thread(
    body: ThreadCreateRequest,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> ThreadOut:
    """Create an empty thread owned by the current user."""
    now = utc_now()
    title = (body.title or "").strip()[:80] or "New chat"
    thread = {
        "thread_id": new_id("th"),
        "user_id": user["user_id"],
        "title": title,
        "summary": "",
        "summary_version": 0,
        "summary_updated_at": None,
        "summarized_message_count": 0,
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    await store.create_thread(thread)
    return ThreadOut.model_validate(thread)


@router.get("/threads/{thread_id}", response_model=ThreadOut)
async def get_thread(
    thread_id: str,
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> ThreadOut:
    """Fetch one owned thread, or 404."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    return ThreadOut.model_validate(thread)


@router.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: str,
    background_tasks: BackgroundTasks,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
    chat_service: ChatService = Depends(get_chat_service),
) -> Response:
    """Archive a thread and refresh the global summary."""
    if thread_id in chat_service.active_threads:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Wait for the current response to finish before deleting this chat.",
        )
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    archived = await store.archive_thread(thread_id, user["user_id"], utc_now())
    if archived is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    background_tasks.add_task(
        chat_service.summary_service.refresh_global_summary, user["user_id"]
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


@router.get("/threads/{thread_id}/messages", response_model=MessageListResponse)
async def list_messages(
    thread_id: str,
    cursor: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1),
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> MessageListResponse:
    """Newest page of history (ascending), with an older-page cursor."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    page_limit, before = page_params(settings, limit, cursor)
    items_desc = await store.list_messages_latest(
        thread_id, user["user_id"], page_limit + 1, before
    )
    has_more = len(items_desc) > page_limit
    page_desc = items_desc[:page_limit]
    next_cursor = (
        encode_cursor(
            ensure_utc(page_desc[-1]["created_at"]), page_desc[-1]["message_id"]
        )
        if has_more and page_desc
        else None
    )
    ordered = list(reversed(page_desc))
    return MessageListResponse(
        items=[MessageOut.model_validate(item) for item in ordered],
        next_cursor=next_cursor,
    )


@router.patch(
    "/threads/{thread_id}/messages/{message_id}/feedback", response_model=MessageOut
)
async def set_message_feedback(
    thread_id: str,
    message_id: str,
    body: FeedbackRequest,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> MessageOut:
    """Save (or clear) a thumb rating on one owned assistant message."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    message = await store.get_message(message_id, user["user_id"], thread_id)
    if message is None or message.get("role") != "assistant":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    updated = await store.update_message(
        message_id, user["user_id"], {"feedback": body.rating}
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    return MessageOut.model_validate(updated)


@router.get("/memory", response_model=MemoryOut)
async def get_memory(
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> MemoryOut:
    """Return the user's global memory for the memory panel."""
    memory = await store.get_user_memory(user["user_id"]) or {}
    return MemoryOut(
        global_summary=str(memory.get("global_summary") or ""),
        included_thread_ids=list(memory.get("included_thread_ids") or []),
        summary_version=int(memory.get("summary_version") or 0),
        updated_at=memory.get("updated_at"),
    )


@router.patch("/memory", response_model=MemoryOut)
async def patch_memory(
    body: MemoryPatchRequest,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> MemoryOut:
    """Replace the global summary (version-checked against concurrent edits)."""
    existing = await store.get_user_memory(user["user_id"])
    expected = int(existing.get("summary_version") or 0) if existing else None
    fields = {
        "global_summary": body.global_summary.strip(),
        "summary_version": (expected or 0) + 1,
        "updated_at": utc_now(),
    }
    if existing is None:
        fields["included_thread_ids"] = []
    saved = await store.save_user_memory(user["user_id"], fields, expected_version=expected)
    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Memory was changed elsewhere. Reopen the panel and try again.",
        )
    return MemoryOut(
        global_summary=str(saved.get("global_summary") or ""),
        included_thread_ids=list(saved.get("included_thread_ids") or []),
        summary_version=int(saved.get("summary_version") or 0),
        updated_at=saved.get("updated_at"),
    )


@router.patch("/threads/{thread_id}/summary", response_model=ThreadOut)
async def patch_thread_summary(
    thread_id: str,
    body: ThreadSummaryPatchRequest,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> ThreadOut:
    """Replace one thread's summary (version-checked against concurrent edits)."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    current_version = int(thread.get("summary_version") or 0)
    updated = await store.update_thread(
        thread_id,
        user["user_id"],
        {
            "summary": body.summary.strip(),
            "summary_version": current_version + 1,
            "summary_updated_at": utc_now(),
        },
        expected={"summary_version": current_version},
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Summary was changed elsewhere. Reopen the panel and try again.",
        )
    return ThreadOut.model_validate(updated)


@router.post("/alerts", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
async def create_alert(
    body: AlertCreateRequest,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> AlertOut:
    """Save a search alert the user can re-check for fresh results."""
    doc = {
        "alert_id": new_id("alr"),
        "user_id": user["user_id"],
        "query": body.query.strip(),
        "location": (body.location or "").strip() or None,
        "time_range": body.time_range,
        "created_at": utc_now(),
        "last_checked_at": None,
        "last_new_count": 0,
        "seen_urls": [],
    }
    created = await store.create_alert(doc)
    return AlertOut.model_validate(created)


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> list[AlertOut]:
    """List the user's saved alerts, newest first."""
    return [AlertOut.model_validate(a) for a in await store.list_alerts(user["user_id"])]


@router.delete("/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert(
    alert_id: str,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> Response:
    """Delete one owned alert."""
    if not await store.delete_alert(alert_id, user["user_id"]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/alerts/{alert_id}/check", response_model=AlertCheckResponse)
async def check_alert(
    alert_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
) -> AlertCheckResponse:
    """Re-run an alert's search and report only URLs not seen before."""
    alert = await store.get_alert(alert_id, user["user_id"])
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    search_client = getattr(request.app.state, "search_client", None)
    if search_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Web search is not configured on this server.",
        )
    query_text = alert["query"]
    if alert.get("location"):
        query_text = f"{query_text} {alert['location']}"
    is_job_query = "job" in query_text.lower() or "hiring" in query_text.lower()
    domains = (
        ["linkedin.com", "indeed.com", "glassdoor.com", "internshala.com", "naukri.com"]
        if is_job_query
        else None
    )
    try:
        found = await search_client.search(
            query_text,
            topic="general",
            time_range=str(alert.get("time_range") or "week"),
            max_results=8,
            include_domains=domains,
        )
    except Exception as exc:  # noqa: BLE001 - provider failure is a 502 for this check
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Alert check failed. Please try again in a moment.",
        ) from exc
    seen = {str(u) for u in (alert.get("seen_urls") or [])}
    new_sources = [
        SourceOut.model_validate(s)
        for s in (found or [])
        if str(s.get("url") or "") and str(s.get("url")) not in seen
    ]
    all_urls = list(seen)
    for source in found or []:
        url = str(source.get("url") or "")
        if url and url not in all_urls:
            all_urls.append(url)
    updated = await store.update_alert(
        alert_id,
        user["user_id"],
        {
            "last_checked_at": utc_now(),
            "last_new_count": len(new_sources),
            "seen_urls": all_urls[:500],
        },
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return AlertCheckResponse(
        alert=AlertOut.model_validate(updated),
        new_sources=new_sources,
        new_count=len(new_sources),
    )


@router.post(
    "/threads/{thread_id}/attachments",
    response_model=AttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    thread_id: str,
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(require_user),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> AttachmentOut:
    """Upload a file to a thread; its text is extracted for context/retrieval."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    raw = await file.read()
    if len(raw) > settings.max_attachment_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File is too large (maximum {settings.max_attachment_bytes // 1_000_000} MB).",
        )
    filename = (file.filename or "upload").strip()[:200] or "upload"
    text = _extract_attachment_text(filename, raw, settings.max_attachment_chars)
    chunks = _chunk_text(text)
    doc = {
        "attachment_id": new_id("att"),
        "user_id": user["user_id"],
        "thread_id": thread_id,
        "name": filename,
        "text": text,
        "chunks": chunks,
        "created_at": utc_now(),
    }
    created = await store.create_attachment(doc)
    return AttachmentOut(
        attachment_id=created["attachment_id"],
        name=created["name"],
        char_count=len(created["text"]),
        chunk_count=len(created["chunks"]),
        created_at=created["created_at"],
    )


@router.get(
    "/threads/{thread_id}/attachments", response_model=list[AttachmentOut]
)
async def list_attachments(
    thread_id: str,
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> list[AttachmentOut]:
    """List files attached to one owned thread."""
    thread = await store.get_thread(thread_id, user["user_id"])
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    docs = await store.list_attachments(thread_id, user["user_id"])
    return [
        AttachmentOut(
            attachment_id=d["attachment_id"],
            name=d["name"],
            char_count=len(str(d.get("text") or "")),
            chunk_count=len(d.get("chunks") or []),
            created_at=d["created_at"],
        )
        for d in docs
    ]


async def get_owned_generated_file(
    store: Store,
    *,
    thread_id: str,
    message_id: str,
    file_id: str,
    user_id: str,
) -> dict[str, Any]:
    """Load one generated file only when its thread, message, and owner all match."""
    thread = await store.get_thread(thread_id, user_id)
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    message = await store.get_message(message_id, user_id, thread_id)
    if message is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    generated = await store.get_generated_file(file_id, user_id, thread_id, message_id)
    if generated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return generated


def _generated_file_bytes(generated: dict[str, Any]) -> bytes:
    """Return stored generated-file bytes as raw bytes."""
    data = generated.get("data") or b""
    if isinstance(data, str):
        return data.encode("utf-8")
    return bytes(data)


@router.get("/threads/{thread_id}/messages/{message_id}/files/{file_id}")
async def download_generated_file(
    thread_id: str,
    message_id: str,
    file_id: str,
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> Response:
    """Download one generated file attached to an owned assistant message."""
    generated = await get_owned_generated_file(
        store,
        thread_id=thread_id,
        message_id=message_id,
        file_id=file_id,
        user_id=user["user_id"],
    )
    data = _generated_file_bytes(generated)
    name = str(generated.get("name") or "file").replace('"', "_")
    mime_type = str(generated.get("mime_type") or "application/octet-stream")
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"
        ),
        "Content-Length": str(len(data)),
    }
    return Response(content=data, media_type=mime_type, headers=headers)


@router.get(
    "/threads/{thread_id}/messages/{message_id}/files/{file_id}/preview",
    response_model=GeneratedFilePreviewOut,
)
async def preview_generated_file(
    thread_id: str,
    message_id: str,
    file_id: str,
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> GeneratedFilePreviewOut:
    """Return structured preview content for a generated file's artifact window."""
    generated = await get_owned_generated_file(
        store,
        thread_id=thread_id,
        message_id=message_id,
        file_id=file_id,
        user_id=user["user_id"],
    )
    data = _generated_file_bytes(generated)
    name = str(generated.get("name") or "file")
    mime_type = str(generated.get("mime_type") or "application/octet-stream")
    preview = generated.get("preview")
    if not isinstance(preview, dict) or not preview:
        preview = await asyncio.to_thread(preview_stored_file, name, mime_type, data)
    raw_blocks = preview.get("blocks")
    blocks = [
        {
            "type": str(block.get("type") or "paragraph"),
            "text": str(block.get("text") or ""),
        }
        for block in (raw_blocks if isinstance(raw_blocks, list) else [])
        if isinstance(block, dict)
    ]
    raw_headers = preview.get("headers")
    raw_rows = preview.get("rows")
    headers = list(raw_headers) if isinstance(raw_headers, (list, tuple)) else []
    rows = [
        list(row)
        for row in (raw_rows if isinstance(raw_rows, list) else [])
        if isinstance(row, (list, tuple))
    ]
    row_count = preview.get("row_count")
    if not isinstance(row_count, int) or row_count < len(rows):
        row_count = len(rows)
    return GeneratedFilePreviewOut(
        file_id=str(generated.get("file_id") or file_id),
        name=name,
        mime_type=mime_type,
        size_bytes=len(data),
        kind=str(preview.get("kind") or "text"),
        title=str(preview.get("title") or name),
        sheet_name=str(preview["sheet_name"]) if preview.get("sheet_name") else None,
        headers=headers,
        rows=rows,
        row_count=row_count,
        blocks=blocks,
        content=str(preview.get("content") or ""),
    )


@router.get("/stats", response_model=StatsOut)
async def get_stats(
    user: dict[str, Any] = Depends(require_user),
    store: Store = Depends(get_store),
) -> StatsOut:
    """Aggregate this user's message/tool/TTFT numbers for the usage panel."""
    messages = await store.list_user_messages(user["user_id"], limit=5000)
    assistants = [m for m in messages if m.get("role") == "assistant"]
    ttfts = [
        int(m["ttft_ms"])
        for m in assistants
        if isinstance(m.get("ttft_ms"), (int, float))
    ]
    traces = [
        trace
        for m in assistants
        for trace in (m.get("tool_trace") or [])
        if isinstance(trace, dict)
    ]
    threads = await store.list_threads(user["user_id"], 5000)
    return StatsOut(
        message_count=len(messages),
        assistant_count=len(assistants),
        thread_count=len(threads),
        avg_ttft_ms=(round(sum(ttfts) / len(ttfts), 1) if ttfts else None),
        tool_calls=len(traces),
        searches=sum(
            1
            for t in traces
            if t.get("tool") in {"tavily_search", "get_jobs", "fetch_url"}
        ),
    )


@router.post("/threads/{thread_id}/messages/stream")
async def stream_message(
    thread_id: str,
    body: MessageCreateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    ctx: dict[str, Any] = Depends(get_session_context),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    chat_service: ChatService = Depends(get_chat_service),
) -> StreamingResponse:
    """Save the user turn, then stream and persist the assistant reply."""
    user = ctx["user"]
    user_id = user["user_id"]
    await check_rate_limit(
        request,
        key=f"messages:{user_id}",
        limit=settings.rate_limit_messages_per_minute,
        window_seconds=60,
        detail="Too many messages. Please slow down and try again shortly.",
    )
    content = body.content.strip()
    if not content:
        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty.",
        )
    if len(content) > settings.max_message_chars:
        raise HTTPException(
            status_code=422,
            detail=f"Message is too long (maximum {settings.max_message_chars} characters).",
        )
    thread = await store.get_thread(thread_id, user_id)
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")

    existing = await store.find_messages_by_request_id(thread_id, user_id, body.request_id)
    if existing:
        assistants = [m for m in existing if m.get("role") == "assistant"]
        if assistants:
            assistant = assistants[0]
            if assistant.get("status") in {"pending", "streaming"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A response is already being generated for this request.",
                )
            return StreamingResponse(
                chat_service.replay_stream(
                    assistant, request_id=body.request_id, thread_id=thread_id
                ),
                media_type="text/event-stream",
                headers=SSE_HEADERS,
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This request was already submitted. Retry with a new request_id.",
        )

    if thread_id in chat_service.active_threads:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    if await store.has_active_generation(thread_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    if thread_id in chat_service.active_threads:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    chat_service.active_threads.add(thread_id)
    try:
        attachment_doc: dict[str, Any] | None = None
        model_text = content
        if body.attachment_id:
            attachment_doc = await store.get_attachment(
                body.attachment_id, user_id, thread_id
            )
            if attachment_doc is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
                )
            model_text = (
                model_text
                + f"\n\n[Attached file: {attachment_doc.get('name', 'file')}]\n"
                + str(attachment_doc.get("text") or "")[:12000]
            )
        else:
            try:
                thread_attachments = await store.list_attachments(thread_id, user_id)
            except Exception:  # noqa: BLE001 - retrieval is best-effort
                thread_attachments = []
            retrieved = _retrieve_chunks(thread_attachments, content, limit=3)
            if retrieved:
                model_text = (
                    model_text
                    + "\n\nRelevant excerpts from files in this thread:\n"
                    + "\n---\n".join(retrieved)
                )
        now, assistant_created = await next_message_times(store, thread_id, user_id)
        user_parts: list[dict[str, Any]] = [{"type": "text", "payload": {"text": content}}]
        if attachment_doc is not None:
            user_parts.append(
                {
                    "type": "file",
                    "payload": {
                        "name": str(attachment_doc.get("name") or "file"),
                        "attachment_id": str(attachment_doc.get("attachment_id") or ""),
                        "char_count": len(str(attachment_doc.get("text") or "")),
                    },
                }
            )
        user_message = {
            "message_id": new_id("msg"),
            "user_id": user_id,
            "thread_id": thread_id,
            "role": "user",
            "content": content,
            "parts": user_parts,
            "status": "completed",
            "model": None,
            "usage": None,
            "request_id": body.request_id,
            "created_at": now,
            "completed_at": now,
        }
        await store.create_message(user_message)
        assistant_id = new_id("msg")
        assistant_message = {
            "message_id": assistant_id,
            "user_id": user_id,
            "thread_id": thread_id,
            "role": "assistant",
            "content": "",
            "parts": [],
            "suggested_questions": [],
            "sources": [],
            "ttft_ms": None,
            "status": "streaming",
            "model": chat_service.llm.model,
            "usage": None,
            "request_id": body.request_id,
            "created_at": assistant_created,
            "completed_at": None,
        }
        await store.create_message(assistant_message)
        await store.update_thread(thread_id, user_id, {"updated_at": now})
        llm_messages = await chat_service.build_llm_messages(
            thread, model_text, exclude_message_id=user_message["message_id"]
        )
    except HTTPException:
        chat_service.active_threads.discard(thread_id)
        raise
    except Exception as exc:  # noqa: BLE001
        chat_service.active_threads.discard(thread_id)
        logger.exception("stream_setup_failed thread_id=%s", thread_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not start the response. Please try again.",
        ) from exc

    background_tasks.add_task(
        chat_service.summary_service.maybe_refresh_thread_summary, thread_id, user_id
    )
    stream = chat_service.generate_stream(
        user_id=user_id,
        thread=thread,
        assistant_id=assistant_id,
        request_id=body.request_id,
        current_text=content,
        llm_messages=llm_messages,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers=SSE_HEADERS,
        background=background_tasks,
    )


@router.post("/threads/{thread_id}/actions", response_model=ActionResponse)
async def submit_action(
    thread_id: str,
    body: ActionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    ctx: dict[str, Any] = Depends(get_session_context),
    _csrf: None = Depends(require_csrf),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    chat_service: ChatService = Depends(get_chat_service),
) -> ActionResponse:
    """Validate a card click and continue the conversation from it."""
    user_id = ctx["user"]["user_id"]
    await check_rate_limit(
        request,
        key=f"actions:{user_id}",
        limit=settings.rate_limit_actions_per_minute,
        window_seconds=60,
        detail="Too many actions. Please slow down and try again shortly.",
    )
    thread = await store.get_thread(thread_id, user_id)
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    target = await store.get_message(body.message_id, user_id, thread_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    has_a2ui = target.get("role") == "assistant" and any(
        isinstance(part, dict) and part.get("type") == "a2ui"
        for part in (target.get("parts") or [])
    )
    if not has_a2ui:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This message has no interactive controls.",
        )
    try:
        action = validate_action_request(
            body.action.model_dump(), max_bytes=min(2000, settings.max_a2ui_payload_bytes)
        )
    except A2UIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    existing = await store.find_messages_by_request_id(thread_id, user_id, body.request_id)
    if existing:
        users = [m for m in existing if m.get("role") == "user"]
        assistants = [m for m in existing if m.get("role") == "assistant"]
        if users and assistants and assistants[0].get("status") == "completed":
            return ActionResponse(
                user_message=MessageOut.model_validate(users[0]),
                assistant_message=MessageOut.model_validate(assistants[0]),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This action was already submitted.",
        )

    if thread_id in chat_service.active_threads:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    if await store.has_active_generation(thread_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    if thread_id in chat_service.active_threads:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A response is already in progress for this thread.",
        )
    chat_service.active_threads.add(thread_id)
    try:
        display_text = action_display_text(action)
        now, assistant_created = await next_message_times(store, thread_id, user_id)
        user_message = {
            "message_id": new_id("msg"),
            "user_id": user_id,
            "thread_id": thread_id,
            "role": "user",
            "content": display_text,
            "parts": [{"type": "text", "payload": {"text": display_text}}],
            "status": "completed",
            "model": None,
            "usage": None,
            "request_id": body.request_id,
            "created_at": now,
            "completed_at": now,
        }
        await store.create_message(user_message)
        assistant_id = new_id("msg")
        assistant_seed = {
            "message_id": assistant_id,
            "user_id": user_id,
            "thread_id": thread_id,
            "role": "assistant",
            "content": "",
            "parts": [],
            "suggested_questions": [],
            "sources": [],
            "ttft_ms": None,
            "status": "streaming",
            "model": chat_service.llm.model,
            "usage": None,
            "request_id": body.request_id,
            "created_at": assistant_created,
            "completed_at": None,
        }
        await store.create_message(assistant_seed)
        await store.update_thread(thread_id, user_id, {"updated_at": now})
        llm_messages = await chat_service.build_llm_messages(
            thread, display_text, exclude_message_id=user_message["message_id"]
        )
        action_ttft: dict[str, int | None] = {"ttft_ms": None}

        def _record_action_ttft(ms: int) -> None:
            """Remember first-token latency for this action reply."""
            action_ttft["ttft_ms"] = ms

        try:
            text, usage = await collect_stream(
                chat_service.llm,
                llm_messages,
                max_tokens=settings.groq_max_completion_tokens,
                on_first_token=_record_action_ttft,
            )
        except Exception as exc:  # noqa: BLE001
            partial = getattr(exc, "partial_text", "") or ""
            failed_parts: list[dict[str, Any]] = []
            if partial.strip():
                failed_parts.append({"type": "text", "payload": {"text": partial}})
            failed_content, cleaned_parts = finalize_parts(failed_parts)
            failed_at = utc_now()
            await store.update_message(
                assistant_id,
                user_id,
                {
                    "content": failed_content,
                    "parts": cleaned_parts,
                    "ttft_ms": action_ttft["ttft_ms"],
                    "status": "failed",
                    "completed_at": failed_at,
                    "error_code": "UPSTREAM_ERROR",
                },
                expected={"status": "streaming"},
            )
            await store.update_thread(thread_id, user_id, {"updated_at": failed_at})
            logger.warning(
                "action_model_failed thread_id=%s message_id=%s error=%s",
                thread_id,
                assistant_id,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Response generation failed. Please try again.",
            ) from exc

        parsed = chat_service.parse_non_streaming(text)
        completed_at = utc_now()
        assistant_updated = await store.update_message(
            assistant_id,
            user_id,
            {
                "content": parsed["content"],
                "parts": parsed["parts"],
                "suggested_questions": parsed.get("suggested_questions", []),
                "ttft_ms": action_ttft["ttft_ms"],
                "status": "completed",
                "usage": usage,
                "completed_at": completed_at,
                "model": chat_service.llm.model,
            },
            expected={"status": "streaming"},
        )
        thread_updates: dict[str, Any] = {"updated_at": completed_at}
        if str(thread.get("title") or "").strip().lower() in {"", "new chat"}:
            thread_updates["title"] = derive_title(display_text)
        await store.update_thread(thread_id, user_id, thread_updates)
        try:
            summary_due = await chat_service.summary_service.is_due(thread_id, user_id)
        except Exception:  # noqa: BLE001 - UI refresh hint is best-effort
            summary_due = False
        background_tasks.add_task(
            chat_service.summary_service.maybe_refresh_thread_summary,
            thread_id,
            user_id,
        )
        assistant_final = assistant_updated or {**assistant_seed, **parsed}
        return ActionResponse(
            user_message=MessageOut.model_validate(user_message),
            assistant_message=MessageOut.model_validate(assistant_final),
            summary_due=summary_due,
        )
    finally:
        chat_service.active_threads.discard(thread_id)


def handle_service_error(exc: ServiceError) -> HTTPException:  # pragma: no cover - helper
    """Convert a ServiceError to an HTTPException."""
    return HTTPException(status_code=exc.status_code, detail=exc.detail)
