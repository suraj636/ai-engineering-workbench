import torch
from transformers.cache_utils import DynamicCache

from inference_lab.cache import (
    CacheStats,
    cache_bytes,
    cache_tokens,
    estimate_kv_bytes_per_token,
)


def test_estimate_kv_bytes_per_token() -> None:
    # 2 (K and V) * 24 layers * 32 KV heads * 64 head dim * 4 bytes.
    assert estimate_kv_bytes_per_token(24, 32, 64) == 393_216


def test_cache_stats_from_dynamic_cache() -> None:
    cache = DynamicCache()
    keys = torch.zeros(1, 2, 5, 4)
    values = torch.zeros(1, 2, 5, 4)
    cache.update(keys, values, 0)

    stats = CacheStats.from_cache(cache)

    assert stats.tokens == 5
    assert stats.layers == 1
    assert stats.bytes == keys.numel() * keys.element_size() * 2
    assert cache_tokens(cache) == 5
    assert cache_bytes(cache) == stats.bytes


def test_empty_cache_stats() -> None:
    stats = CacheStats.from_cache(None)
    assert stats.tokens == 0
    assert stats.layers == 0
    assert stats.bytes == 0
