"""Web search providers (Tavily live, mock offline) behind one small interface."""

from __future__ import annotations

import re
from typing import Any, Protocol
from urllib.parse import quote_plus

import httpx

from .config import Settings


class SearchError(RuntimeError):
    """Raised when a web search fails; chat should degrade gracefully, not crash."""


class SearchClient(Protocol):
    """Interface every search provider implements."""

    provider_name: str

    async def search(
        self,
        query: str,
        *,
        topic: str = "general",
        time_range: str | None = None,
        max_results: int | None = None,
        include_domains: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Search the web and return normalised sources."""
        ...

    async def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        """Fetch readable content for specific URLs."""
        ...


def _clean_text(value: Any, max_chars: int) -> str:
    """Collapse whitespace and clip text so prompts/UI stay a sane size."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def normalize_results(raw_results: Any, *, max_results: int) -> list[dict[str, Any]]:
    """Turn provider results into the stored source shape, dropping unsafe rows."""
    if not isinstance(raw_results, list):
        return []
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith("https://") or url in seen_urls:
            continue
        seen_urls.add(url)
        title = _clean_text(item.get("title"), 200) or url
        snippet = _clean_text(item.get("content") or item.get("snippet"), 600)
        published = item.get("published_date")
        published_date = str(published).strip()[:40] if published else None
        raw_score = item.get("score")
        score = float(raw_score) if isinstance(raw_score, (int, float)) else None
        sources.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "published_date": published_date,
                "score": score,
            }
        )
        if len(sources) >= max_results:
            break
    return sources


class TavilyClient:
    """Live Tavily search via its REST API (key stays server-side)."""

    provider_name = "tavily"

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Remember endpoint settings; the key is only sent as a Bearer header."""
        if not settings.tavily_api_key.strip():
            raise SearchError("TAVILY_API_KEY is required when search is enabled")
        self.settings = settings
        self._api_key = settings.tavily_api_key.strip()
        self._base_url = settings.tavily_base_url.rstrip("/")
        self._transport = transport

    async def search(
        self,
        query: str,
        *,
        topic: str = "general",
        time_range: str | None = None,
        max_results: int | None = None,
        include_domains: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Run one Tavily search and return normalised sources."""
        limit = int(max_results or self.settings.search_max_results)
        payload: dict[str, Any] = {
            "query": query[:400],
            "search_depth": self.settings.search_depth,
            "max_results": limit,
            "topic": topic if topic in {"general", "news", "finance"} else "general",
            "include_published_date": True,
            "include_answer": False,
            "chunks_per_source": 2,
        }
        if include_domains:
            payload["include_domains"] = list(include_domains)[:5]
        if time_range in {"day", "week", "month", "year", "d", "w", "m", "y"}:
            payload["time_range"] = time_range
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            self.settings.search_timeout_seconds, connect=5.0, write=10.0, pool=5.0
        )
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(
                    f"{self._base_url}/search", headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise SearchError("Web search request failed") from exc
        if response.status_code >= 400:
            raise SearchError(f"Web search failed with HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise SearchError("Web search returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SearchError("Web search returned an unexpected response")
        return normalize_results(data.get("results"), max_results=limit)

    async def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        """Fetch readable content for specific public URLs via Tavily Extract."""
        clean_urls = [
            url.strip()[:2000]
            for url in (urls or [])
            if isinstance(url, str) and url.strip().startswith("https://")
        ][:3]
        if not clean_urls:
            raise SearchError("A valid https URL is required to fetch a page")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            self.settings.search_timeout_seconds, connect=5.0, write=10.0, pool=5.0
        )
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(
                    f"{self._base_url}/extract",
                    headers=headers,
                    json={"urls": clean_urls, "format": "markdown"},
                )
        except httpx.HTTPError as exc:
            raise SearchError("Page fetch request failed") from exc
        if response.status_code >= 400:
            raise SearchError(f"Page fetch failed with HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise SearchError("Page fetch returned invalid JSON") from exc
        raw_results = data.get("results") if isinstance(data, dict) else []
        sources: list[dict[str, Any]] = []
        for item in raw_results or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url.startswith("https://"):
                continue
            content = _clean_text(item.get("raw_content") or item.get("content"), 2400)
            if not content:
                continue
            sources.append(
                {
                    "title": _clean_text(item.get("title"), 200) or url,
                    "url": url,
                    "snippet": content,
                    "published_date": str(item.get("published_date") or "")[:40] or None,
                    "score": None,
                }
            )
        return sources


class MockSearchClient:
    """Deterministic offline search for tests and demos."""

    provider_name = "mock"

    def __init__(self, *, default_results: int = 3) -> None:
        """Configure how many fake sources each mock search returns."""
        self.default_results = default_results

    async def search(
        self,
        query: str,
        *,
        topic: str = "general",
        time_range: str | None = None,
        max_results: int | None = None,
        include_domains: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return canned sources shaped like Tavily results, tuned to the query."""
        limit = int(max_results or self.default_results)
        slug = quote_plus(query[:80])
        topics = [topic, "general", "news"][:limit]
        sources: list[dict[str, Any]] = []
        for index in range(limit):
            kind = topics[index] if index < len(topics) else "general"
            sources.append(
                {
                    "title": f"{query[:80]} — {kind} overview {index + 1}",
                    "url": f"https://example.com/search/{slug}?part={index + 1}",
                    "snippet": (
                        f"Mock source {index + 1} about \"{query[:120]}\". "
                        "This deterministic snippet stands in for a real Tavily result chunk."
                    ),
                    "published_date": "2026-12-17",
                    "score": 0.9 - index * 0.1,
                }
            )
        return sources

    async def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        """Return canned page content for offline demos/tests."""
        sources: list[dict[str, Any]] = []
        for url in [u.strip() for u in (urls or []) if isinstance(u, str) and u.strip().startswith("https://")][:3]:
            sources.append(
                {
                    "title": f"Fetched page — {url[:80]}",
                    "url": url,
                    "snippet": f"Mock extracted markdown content for {url}. This stands in for a real page fetch.",
                    "published_date": None,
                    "score": None,
                }
            )
        return sources


def create_search_client(settings: Settings) -> SearchClient | None:
    """Build the search client the settings ask for, or None when search is off."""
    backend = settings.resolved_search()
    if backend == "off":
        return None
    if backend == "tavily":
        return TavilyClient(settings)
    return MockSearchClient(default_results=settings.search_max_results)
