"""Metrics collected during generation."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolated percentile without a NumPy dependency."""

    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (len(ordered) - 1) * (pct / 100.0)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return float(ordered[int(rank)])
    weight = rank - lower
    return float(ordered[lower] * (1.0 - weight) + ordered[upper] * weight)


@dataclass
class GenerationMetrics:
    """Latency, throughput, cache, and speculative-decoding metrics."""

    mode: str = "cache"
    prompt_tokens: int = 0
    generated_tokens: int = 0
    prefill_ms: float = 0.0
    ttft_ms: float = 0.0
    total_ms: float = 0.0
    decode_times_ms: list[float] = field(default_factory=list)
    prefill_tokens_per_sec: float = 0.0
    decode_tokens_per_sec: float = 0.0
    total_tokens_per_sec: float = 0.0
    itl_mean_ms: float = 0.0
    itl_p95_ms: float = 0.0
    kv_cache_bytes: int = 0
    kv_cache_tokens: int = 0
    kv_cache_layers: int = 0
    draft_tokens: int = 0
    accepted_tokens: int = 0
    rejected_tokens: int = 0
    verification_steps: int = 0
    acceptance_rate: float | None = None
    finish_reason: str = "stop"

    def finalize(self) -> "GenerationMetrics":
        """Compute derived metrics after generation finishes."""

        if self.prefill_ms > 0:
            self.prefill_tokens_per_sec = self.prompt_tokens / (
                self.prefill_ms / 1000.0
            )
        else:
            self.prefill_tokens_per_sec = 0.0

        decode_ms = max(0.0, self.total_ms - self.prefill_ms)
        # In cache/no-cache modes the first token comes from the prefill pass.
        # In speculative mode the first token is produced by a decode step.
        first_token_from_prefill = self.mode in {"cache", "no_cache"}
        decode_tokens = max(
            0, self.generated_tokens - (1 if first_token_from_prefill else 0)
        )
        self.decode_tokens_per_sec = (
            decode_tokens / (decode_ms / 1000.0) if decode_ms > 0 else 0.0
        )
        self.total_tokens_per_sec = (
            self.generated_tokens / (self.total_ms / 1000.0)
            if self.total_ms > 0
            else 0.0
        )
        self.itl_mean_ms = (
            sum(self.decode_times_ms) / len(self.decode_times_ms)
            if self.decode_times_ms
            else 0.0
        )
        self.itl_p95_ms = percentile(self.decode_times_ms, 95)
        self.acceptance_rate = (
            self.accepted_tokens / self.draft_tokens
            if self.draft_tokens
            else None
        )
        self.rejected_tokens = max(0, self.draft_tokens - self.accepted_tokens)
        return self

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable, finalized metrics object."""

        return asdict(self.finalize())
