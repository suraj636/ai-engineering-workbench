"""FastAPI server for the SmolLM inference lab."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Iterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from inference_lab.config import load_config
from inference_lab.engine import ModelEngine

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

config = load_config()
engine = ModelEngine(config)


@asynccontextmanager
async def lifespan(_: FastAPI):
    engine.load_in_background()
    yield


app = FastAPI(
    title="SmolLM Inference Lab",
    description="A small instrumented lab for prefill, decode, KV cache, and speculative decoding.",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ChatMessage(BaseModel):
    role: str = "user"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    max_new_tokens: int = Field(64, ge=1, le=256)
    temperature: float = Field(0.7, ge=0.0, le=2.0)
    top_p: float = Field(0.9, ge=0.0, le=1.0)
    use_cache: bool = True
    speculative: bool = False
    draft_tokens: int = Field(3, ge=1, le=8)


class BenchmarkRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    max_new_tokens: int = Field(16, ge=1, le=64)
    compare: str = Field("cache", pattern="^(cache|speculative)$")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "status": engine.status}


@app.get("/api/health")
def api_health() -> dict:
    return health()


@app.get("/api/status")
def status() -> dict:
    return engine.status_dict()


@app.post("/api/chat")
def chat(request: ChatRequest) -> StreamingResponse:
    if engine.status != "ready":
        raise HTTPException(
            status_code=503,
            detail={
                "message": engine.status_message,
                "status": engine.status,
            },
        )

    messages = [message.model_dump() for message in request.messages]

    def event_stream() -> Iterator[str]:
        try:
            for event in engine.generate_chat(
                messages=messages,
                max_new_tokens=request.max_new_tokens,
                temperature=request.temperature,
                top_p=request.top_p,
                use_cache=request.use_cache,
                speculative=request.speculative,
                draft_tokens=request.draft_tokens,
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001 - shown in the UI
            yield (
                "data: "
                + json.dumps(
                    {"type": "error", "message": str(exc)},
                    ensure_ascii=False,
                )
                + "\n\n"
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/benchmark")
def benchmark(request: BenchmarkRequest) -> dict:
    if engine.status != "ready":
        raise HTTPException(
            status_code=503,
            detail={
                "message": engine.status_message,
                "status": engine.status,
            },
        )

    results = engine.benchmark(
        messages=[{"role": "user", "content": request.prompt}],
        max_new_tokens=request.max_new_tokens,
        compare=request.compare,
    )
    return {"results": results}
