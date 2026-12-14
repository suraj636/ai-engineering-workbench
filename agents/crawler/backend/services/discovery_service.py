"""Sitemap discovery, robots.txt policy, and polite request pacing."""

from __future__ import annotations

import asyncio
import logging
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .url_registry import normalize_url

log = logging.getLogger(__name__)


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_sitemap_document(xml_text: str) -> tuple[list[str], list[str]]:
    """Return (page URLs, child sitemap URLs) from a sitemap or index."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return [], []

    pages: list[str] = []
    sitemaps: list[str] = []
    for node in root.iter():
        if _localname(node.tag) != "loc" or not node.text:
            continue
        value = node.text.strip()
        if not value:
            continue
        if value.lower().endswith((".xml", ".xml.gz")):
            sitemaps.append(value)
        else:
            pages.append(value)
    return pages, sitemaps


class RobotsGate:
    """Cached robots.txt decision for one site."""

    _cache: dict[str, tuple[float, RobotFileParser | None, list[str]]] = {}
    _cache_ttl_seconds = 300.0

    def __init__(
        self,
        homepage: str,
        *,
        user_agent: str,
        timeout: float = 10.0,
        enabled: bool = True,
    ) -> None:
        self.homepage = homepage
        self.user_agent = user_agent
        self.timeout = timeout
        self.enabled = enabled
        self._parser: RobotFileParser | None = None
        self._loaded = False
        self._sitemaps: list[str] = []

    async def load(self) -> None:
        if self._loaded or not self.enabled:
            return
        self._loaded = True
        parsed = urlsplit(self.homepage)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        cached = self._cache.get(robots_url)
        if cached and time.monotonic() - cached[0] < self._cache_ttl_seconds:
            self._parser = cached[1]
            self._sitemaps = list(cached[2])
            return
        try:
            async with httpx.AsyncClient(
                follow_redirects=True,
                timeout=self.timeout,
                headers={"User-Agent": self.user_agent},
            ) as client:
                response = await client.get(robots_url)
            if response.status_code >= 400:
                self._cache[robots_url] = (time.monotonic(), None, [])
                return
            parser = RobotFileParser()
            parser.set_url(robots_url)
            parser.parse(response.text.splitlines())
            self._parser = parser
            self._sitemaps = [
                line.split(":", 1)[1].strip()
                for line in response.text.splitlines()
                if line.lower().startswith("sitemap:")
            ]
            self._cache[robots_url] = (
                time.monotonic(),
                self._parser,
                list(self._sitemaps),
            )
        except Exception as exc:  # a missing robots file must not stop a crawl
            log.info("robots_unavailable url=%s error=%s", robots_url, exc)

    def allowed(self, url: str) -> bool:
        if not self.enabled or self._parser is None:
            return True
        return self._parser.can_fetch(self.user_agent, url)

    def crawl_delay(self) -> float:
        if not self.enabled or self._parser is None:
            return 0.0
        delay = self._parser.crawl_delay(self.user_agent)
        return float(delay or 0.0)

    @property
    def sitemaps(self) -> list[str]:
        return list(self._sitemaps)


class SitemapDiscovery:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout: float = 15.0,
        max_urls: int = 200,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_urls = max_urls

    async def discover(self, homepage: str, robots_sitemaps: list[str] | None = None) -> list[str]:
        parsed = urlsplit(homepage)
        roots = [f"{parsed.scheme}://{parsed.netloc}/sitemap.xml"]
        roots.extend(robots_sitemaps or [])
        seen_sitemaps: set[str] = set()
        seen_pages: set[str] = set()
        pages: list[str] = []
        queue = list(roots)

        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=self.timeout,
            headers={"User-Agent": self.user_agent},
        ) as client:
            while queue and len(seen_sitemaps) < 8 and len(pages) < self.max_urls:
                sitemap_url = queue.pop(0)
                if sitemap_url in seen_sitemaps:
                    continue
                seen_sitemaps.add(sitemap_url)
                try:
                    response = await client.get(sitemap_url)
                    if response.status_code >= 400 or not response.text.strip():
                        continue
                    page_urls, child_sitemaps = parse_sitemap_document(response.text)
                except Exception as exc:
                    log.info("sitemap_unavailable url=%s error=%s", sitemap_url, exc)
                    continue

                for page_url in page_urls:
                    normalized = normalize_url(page_url)
                    if normalized and normalized not in seen_pages:
                        seen_pages.add(normalized)
                        pages.append(normalized)
                        if len(pages) >= self.max_urls:
                            break
                for child in child_sitemaps:
                    absolute = normalize_url(urljoin(sitemap_url, child))
                    if absolute and absolute not in seen_sitemaps:
                        queue.append(absolute)
        return pages


class DomainRateLimiter:
    """Serialize request starts per host so a crawl is not a burst."""

    def __init__(self, delay_seconds: float = 0.2) -> None:
        self.base_delay = max(0.0, delay_seconds)
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def wait(self, url: str, robots_delay: float = 0.0) -> None:
        host = urlsplit(url).netloc.lower()
        lock = self._locks.setdefault(host, asyncio.Lock())
        delay = max(self.base_delay, robots_delay)
        async with lock:
            now = time.monotonic()
            wait_for = self._last.get(host, 0.0) + delay - now
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._last[host] = time.monotonic()
