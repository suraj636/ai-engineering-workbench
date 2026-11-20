"""Deterministic URL normalization, deduplication, and domain policy.

The crawler never asks a model which links to follow. This module is the single
source of truth for URL identity, so the same page reached through a redirect,
a tracking parameter, or a trailing slash is crawled once.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "gclsrc",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "ref",
    "referrer",
}
TRACKING_PREFIXES = ("utm_", "pk_", "hsa_")

SKIP_EXTENSIONS = {
    ".7z",
    ".avi",
    ".bmp",
    ".css",
    ".csv",
    ".doc",
    ".docx",
    ".eot",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".json",
    ".m4a",
    ".m4v",
    ".mov",
    ".mp3",
    ".mp4",
    ".mpeg",
    ".ogg",
    ".otf",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".rar",
    ".rss",
    ".svg",
    ".tar",
    ".tgz",
    ".tif",
    ".tiff",
    ".ttf",
    ".wav",
    ".webm",
    ".webp",
    ".woff",
    ".woff2",
    ".xls",
    ".xlsx",
    ".xml",
    ".zip",
}

EXCLUDED_PATH_PARTS = {
    "/wp-admin",
    "/wp-login",
    "/login",
    "/logout",
    "/signin",
    "/signup",
    "/register",
    "/cart",
    "/checkout",
    "/account",
    "/admin",
}

_INDEX_FILES = ("index.html", "index.htm", "default.html", "default.htm")
_WHITESPACE = re.compile(r"\s+")


class UrlPolicy:
    """Allow only the homepage's own site (including the www variant)."""

    def __init__(self, homepage: str) -> None:
        host = (urlsplit(homepage).hostname or "").lower().rstrip(".")
        if not host:
            raise ValueError("homepage has no hostname")
        self.root_host = host[4:] if host.startswith("www.") else host

    def same_site(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
        return host == self.root_host

    def is_crawlable(
        self,
        url: str,
        *,
        allowed_patterns: Iterable[str] | None = None,
        denied_patterns: Iterable[str] | None = None,
    ) -> bool:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False
        if not self.same_site(url):
            return False

        path = parsed.path.lower()
        if path.endswith(tuple(SKIP_EXTENSIONS)):
            return False
        if any(part in path for part in EXCLUDED_PATH_PARTS):
            return False

        if allowed_patterns and not any(re.search(p, url) for p in allowed_patterns):
            return False
        if denied_patterns and any(re.search(p, url) for p in denied_patterns):
            return False
        return True


def _clean_query(query: str) -> str:
    pairs = []
    for key, value in parse_qsl(query, keep_blank_values=False):
        lowered = key.lower()
        if lowered in TRACKING_PARAMS or lowered.startswith(TRACKING_PREFIXES):
            continue
        pairs.append((key, value))
    return urlencode(pairs, doseq=True)


def _clean_path(path: str) -> str:
    if not path:
        return "/"
    path = re.sub(r"/{2,}", "/", path)
    last = path.rsplit("/", 1)[-1].lower()
    if last in _INDEX_FILES:
        path = path[: -len(last)]
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return path or "/"


def normalize_url(url: str, base: str | None = None) -> str | None:
    """Return a stable absolute URL, or None for non-crawlable schemes."""
    raw = (url or "").strip()
    if not raw or raw.startswith("#"):
        return None
    if raw.lower().startswith(("mailto:", "tel:", "javascript:", "data:", "ftp:")):
        return None

    absolute = urljoin(base, raw) if base else raw
    try:
        parsed = urlsplit(absolute)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None

    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError:
        return None
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"

    path = _clean_path(parsed.path)
    query = _clean_query(parsed.query)
    return urlunsplit((scheme, host, path, query, ""))


def dedupe_key(url: str) -> str:
    """Registry key: ignore scheme/www and trailing index files."""
    normalized = normalize_url(url)
    if normalized is None:
        return ""
    parsed = urlsplit(normalized)
    host = parsed.hostname or ""
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path or "/"
    return f"{host}{path}" + (f"?{parsed.query}" if parsed.query else "")


def register_link(
    registry: dict[str, dict[str, Any]],
    href: str,
    *,
    base_url: str,
    parent_depth: int,
    max_depth: int,
    policy: UrlPolicy,
    source_url: str,
) -> str | None:
    """Add one link to the registry. Returns the new key when it was added."""
    normalized = normalize_url(href, base=base_url)
    if not normalized or not policy.is_crawlable(normalized):
        return None
    depth = parent_depth + 1
    if depth > max_depth:
        return None
    key = dedupe_key(normalized)
    if not key or key in registry:
        return None
    registry[key] = {
        "key": key,
        "url": normalized,
        "depth": depth,
        "status": "pending",
        "source": source_url,
    }
    return key


def register_links(
    registry: dict[str, dict[str, Any]],
    links: Iterable[str],
    *,
    base_url: str,
    parent_depth: int,
    max_depth: int,
    policy: UrlPolicy,
    source_url: str,
) -> list[str]:
    added: list[str] = []
    for href in links:
        key = register_link(
            registry,
            href,
            base_url=base_url,
            parent_depth=parent_depth,
            max_depth=max_depth,
            policy=policy,
            source_url=source_url,
        )
        if key:
            added.append(key)
    return added


def pending_keys(registry: dict[str, dict[str, Any]]) -> list[str]:
    return [
        key
        for key, entry in registry.items()
        if entry.get("status") == "pending"
    ]


def next_pending(registry: dict[str, dict[str, Any]], limit: int) -> list[str]:
    """BFS order: registry insertion order, capped by max_pages and batch size."""
    keys = pending_keys(registry)
    return keys[: max(0, limit)]


def summarize_registry(registry: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts = {"pending": 0, "crawled": 0, "failed": 0}
    for entry in registry.values():
        status = entry.get("status", "pending")
        if status in counts:
            counts[status] += 1
    return counts


def is_sitemap_url(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return path.endswith(".xml") and ("sitemap" in path or path.endswith("sitemap.xml"))
