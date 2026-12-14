"""Configuration for the local inference lab."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class EngineConfig:
    """Model and runtime settings.

    Defaults target a CPU-only laptop with 16 GB RAM. Both models are
    instruction-tuned SmolLM variants and share the same tokenizer, which is
    required for the speculative decoding demo.
    """

    target_model_id: str = "HuggingFaceTB/SmolLM-1.7B-Instruct"
    draft_model_id: str = "HuggingFaceTB/SmolLM-135M-Instruct"
    device: str = "cpu"
    threads: int = 6
    dtype_name: str = "float32"
    default_max_new_tokens: int = 64
    default_temperature: float = 0.7
    default_top_p: float = 0.9
    default_draft_tokens: int = 3
    cache_dir: str | None = None
    local_files_only: bool | None = None


def load_config() -> EngineConfig:
    """Build a config from environment variables, with laptop-safe defaults."""

    threads_raw = os.environ.get("INFERENCE_THREADS", "6").strip()
    try:
        threads = max(1, min(16, int(threads_raw)))
    except ValueError:
        threads = 6

    local_raw = os.environ.get("INFERENCE_LOCAL_ONLY", "auto").strip().lower()
    if local_raw in {"1", "true", "yes", "on"}:
        local_files_only: bool | None = True
    elif local_raw in {"0", "false", "no", "off"}:
        local_files_only = False
    else:
        local_files_only = None

    return EngineConfig(
        target_model_id=os.environ.get(
            "INFERENCE_TARGET_MODEL", "HuggingFaceTB/SmolLM-1.7B-Instruct"
        ),
        draft_model_id=os.environ.get(
            "INFERENCE_DRAFT_MODEL", "HuggingFaceTB/SmolLM-135M-Instruct"
        ),
        device=os.environ.get("INFERENCE_DEVICE", "cpu"),
        threads=threads,
        dtype_name=os.environ.get("INFERENCE_DTYPE", "float32"),
        default_max_new_tokens=int(
            os.environ.get("INFERENCE_MAX_NEW_TOKENS", "64")
        ),
        default_temperature=float(
            os.environ.get("INFERENCE_TEMPERATURE", "0.7")
        ),
        default_top_p=float(os.environ.get("INFERENCE_TOP_P", "0.9")),
        default_draft_tokens=int(
            os.environ.get("INFERENCE_DRAFT_TOKENS", "3")
        ),
        cache_dir=os.environ.get("INFERENCE_CACHE_DIR") or None,
        local_files_only=local_files_only,
    )
