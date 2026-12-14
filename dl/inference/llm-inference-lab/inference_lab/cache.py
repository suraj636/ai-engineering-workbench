"""KV cache inspection helpers.

The implementation supports both the newer ``Cache.layers`` API and the older
``key_cache`` / ``value_cache`` lists so the lab remains readable across
Transformers versions.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch


def _tensor_bytes(value: object) -> int:
    if torch.is_tensor(value):
        return int(value.numel() * value.element_size())
    return 0


def cache_layer_count(cache: object) -> int:
    """Return the number of layers represented in a cache."""

    if cache is None:
        return 0
    layers = getattr(cache, "layers", None)
    if layers is not None:
        return len(layers)
    key_cache = getattr(cache, "key_cache", None)
    if key_cache is not None:
        return len(key_cache)
    return 0


def cache_tokens(cache: object) -> int:
    """Return the number of cached positions."""

    if cache is None:
        return 0
    try:
        return int(cache.get_seq_length())
    except Exception:
        pass
    layers = getattr(cache, "layers", None)
    if layers:
        keys = getattr(layers[0], "keys", None)
        if torch.is_tensor(keys):
            return int(keys.shape[-2])
    key_cache = getattr(cache, "key_cache", None)
    if key_cache and torch.is_tensor(key_cache[0]):
        return int(key_cache[0].shape[-2])
    return 0


def cache_bytes(cache: object) -> int:
    """Return the bytes used by all cached keys and values."""

    if cache is None:
        return 0

    total = 0
    layers = getattr(cache, "layers", None)
    if layers is not None:
        for layer in layers:
            total += _tensor_bytes(getattr(layer, "keys", None))
            total += _tensor_bytes(getattr(layer, "values", None))
        return total

    for attribute in ("key_cache", "value_cache"):
        for tensor in getattr(cache, attribute, []) or []:
            total += _tensor_bytes(tensor)
    return total


def estimate_kv_bytes_per_token(
    num_layers: int,
    num_kv_heads: int,
    head_dim: int,
    bytes_per_element: int = 4,
) -> int:
    """Return the KV cache bytes required per token.

    Every layer stores one key and one value vector for every KV head.
    """

    return 2 * num_layers * num_kv_heads * head_dim * bytes_per_element


@dataclass(frozen=True)
class CacheStats:
    """A snapshot of cache occupancy."""

    tokens: int
    layers: int
    bytes: int

    @property
    def mib(self) -> float:
        return self.bytes / (1024 * 1024)

    @classmethod
    def from_cache(cls, cache: object) -> "CacheStats":
        return cls(
            tokens=cache_tokens(cache),
            layers=cache_layer_count(cache),
            bytes=cache_bytes(cache),
        )

    @classmethod
    def empty(cls) -> "CacheStats":
        return cls(tokens=0, layers=0, bytes=0)
