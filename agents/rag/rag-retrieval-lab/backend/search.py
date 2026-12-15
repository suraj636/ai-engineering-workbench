"""Pure search helpers: reciprocal rank fusion and score conversion."""
from __future__ import annotations

import math


def sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


def rrf_fuse(
    dense: list[dict],
    bm25: list[dict],
    rrf_k: int = 60,
) -> list[dict]:
    """Fuse ranked dense and BM25 lists with Reciprocal Rank Fusion.

    Each input item must have ``id`` and its payload fields. Ranks are 1-based.
    Items that appear in both lists get contributions from both ranks.
    """
    merged: dict[object, dict] = {}

    for rank, item in enumerate(dense, start=1):
        key = item["id"]
        entry = dict(item)
        entry["bm25_rank"] = None
        entry["bm25_score"] = None
        entry["dense_rank"] = rank
        entry["dense_score"] = float(item.get("dense_score", 0.0))
        merged[key] = entry

    for rank, item in enumerate(bm25, start=1):
        key = item["id"]
        entry = merged.get(key)
        if entry is None:
            entry = dict(item)
            entry["dense_rank"] = None
            entry["dense_score"] = None
            merged[key] = entry
        entry["bm25_rank"] = rank
        entry["bm25_score"] = float(item.get("bm25_score", 0.0))

    results: list[dict] = []
    for entry in merged.values():
        score = 0.0
        if entry.get("dense_rank") is not None:
            score += 1.0 / (rrf_k + entry["dense_rank"])
        if entry.get("bm25_rank") is not None:
            score += 1.0 / (rrf_k + entry["bm25_rank"])
        entry["rrf_score"] = score
        results.append(entry)

    results.sort(
        key=lambda item: (
            -item["rrf_score"],
            item.get("dense_rank") if item.get("dense_rank") is not None else 10**9,
            item.get("bm25_rank") if item.get("bm25_rank") is not None else 10**9,
        )
    )
    for rank, entry in enumerate(results, start=1):
        entry["rrf_rank"] = rank
    return results
