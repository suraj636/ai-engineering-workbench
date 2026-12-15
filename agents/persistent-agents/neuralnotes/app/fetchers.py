from __future__ import annotations

import calendar
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from .config import Settings, SourceConfig
from .policy import Policy, load_policy
from .schemas import ArticleContent, Entry
from .utils import canonicalize_url, clean_text


class FetchError(RuntimeError):
    pass


class PolicyViolationError(FetchError):
    pass


def _feed_datetime(item: Any) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = item.get(key)
        if value:
            try:
                return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                pass
    for key in ("published", "updated", "created"):
        raw = item.get(key)
        if raw:
            try:
                parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.astimezone(timezone.utc)
            except ValueError:
                continue
    return None


def _feed_content(item: Any) -> str:
    contents = item.get("content") or []
    candidates = [entry.get("value", "") for entry in contents if isinstance(entry, dict)]
    candidates.append(item.get("summary", "") or "")
    candidates.append(item.get("description", "") or "")
    return max(candidates, key=len, default="")


def _matches(pattern: str | None, url: str) -> bool:
    if not pattern:
        return False
    parsed = urlparse(url)
    path_query = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    return bool(re.search(pattern, url) or re.search(pattern, path_query))


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = clean_text(soup.get_text(" ", strip=True))
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def _same_host(url_a: str, url_b: str) -> bool:
    host_a = urlparse(url_a).netloc.lower().removeprefix("www.")
    host_b = urlparse(url_b).netloc.lower().removeprefix("www.")
    return host_a == host_b


class Fetcher:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
        policy: Policy | None = None,
    ):
        self.settings = settings
        self.policy = policy or load_policy(settings)
        self._owns_client = client is None
        self.client = client or httpx.Client(
            follow_redirects=True,
            timeout=httpx.Timeout(settings.fetch_timeout_seconds, connect=15.0),
            headers={"User-Agent": "NeuralNotes/1.0 (+personal research agent)"},
        )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def _get(self, url: str) -> httpx.Response:
        allowed, reason = self.policy.validate_url(url)
        if not allowed:
            raise PolicyViolationError(f"blocked URL {url}: {reason}")
        last_error: Exception | None = None
        for _ in range(2):
            try:
                response = self.client.get(url)
                response.raise_for_status()
                return response
            except httpx.HTTPError as exc:
                last_error = exc
        raise FetchError(f"could not fetch {url}: {last_error}")

    # --------------------------------------------------------------- discovery
    def discover(self, source: SourceConfig) -> list[Entry]:
        raw: list[Entry] = []
        errors: list[str] = []
        if source.feed_url:
            raw.extend(self._discover_feed(source))
        html_urls: list[str] = []
        if source.url and not source.feed_url:
            html_urls.append(source.url)
        html_urls.extend(source.pages)
        for page_url in dict.fromkeys(html_urls):
            try:
                raw.extend(self._discover_html(source, page_url))
            except PolicyViolationError:
                raise
            except FetchError as exc:
                errors.append(str(exc))
        if not raw and errors:
            raise FetchError("; ".join(errors))
        seen: set[str] = set()
        unique: list[Entry] = []
        for entry in raw:
            if entry.canonical_url in seen:
                continue
            seen.add(entry.canonical_url)
            unique.append(entry)
        cap = max(source.max_items, source.max_items * (1 + len(source.pages)))
        return unique[:cap]

    def _discover_feed(self, source: SourceConfig) -> list[Entry]:
        response = self._get(source.feed_url or source.url or "")
        parsed = feedparser.parse(response.content)
        entries: list[Entry] = []
        for item in parsed.entries[: source.max_items]:
            link = clean_text(item.get("link"))
            if not link:
                continue
            allowed, _reason = self.policy.validate_url(link)
            if not allowed:
                continue
            title = clean_text(item.get("title")) or link
            entries.append(
                Entry(
                    source_id=source.id,
                    source_name=source.name,
                    title=title,
                    url=link,
                    canonical_url=canonicalize_url(link),
                    published_at=_feed_datetime(item),
                    summary=_html_to_text(item.get("summary", "") or ""),
                    content_html=_feed_content(item),
                    author=clean_text(item.get("author")) or None,
                )
            )
        return entries

    def _discover_html(self, source: SourceConfig, page_url: str) -> list[Entry]:
        response = self._get(page_url)
        soup = BeautifulSoup(response.text, "html.parser")
        anchors: list[Any] = []
        if source.link_selector:
            anchors = soup.select(source.link_selector)
        if not anchors:
            anchors = soup.find_all("a", href=True)
        base_url = str(response.url)
        best: dict[str, tuple[int, Entry]] = {}
        for anchor in anchors:
            href = clean_text(anchor.get("href"))
            if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
                continue
            full_url = urljoin(base_url, href)
            parsed = urlparse(full_url)
            if parsed.scheme not in {"http", "https"}:
                continue
            if source.url and not _same_host(full_url, base_url):
                continue
            allowed, _reason = self.policy.validate_url(full_url)
            if not allowed:
                continue
            if source.include_regex and not _matches(source.include_regex, full_url):
                continue
            if source.exclude_regex and _matches(source.exclude_regex, full_url):
                continue
            title, score = self._anchor_title(anchor, parsed, source)
            canonical = canonicalize_url(full_url)
            existing = best.get(canonical)
            if existing and existing[0] >= score:
                continue
            best[canonical] = (
                score,
                Entry(
                    source_id=source.id,
                    source_name=source.name,
                    title=title,
                    url=full_url,
                    canonical_url=canonical,
                ),
            )
        return [entry for _score, entry in best.values()]

    @staticmethod
    def _anchor_title(anchor: Any, parsed: Any, source: SourceConfig) -> tuple[str, int]:
        if source.title_selector:
            selected = anchor.select_one(source.title_selector)
            if selected:
                value = clean_text(selected.get_text(" ", strip=True))
                if value:
                    return value, 5
        event_name = clean_text(anchor.get("data-event-content-name"))
        if event_name:
            event_name = re.sub(r"\s*[-–]\s*Learn more\s*$", "", event_name, flags=re.IGNORECASE)
            if event_name:
                return event_name, 4
        slug = parsed.path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        aria = clean_text(anchor.get("aria-label"))
        heading = anchor.find(["h1", "h2", "h3", "h4"])
        text = clean_text((heading or anchor).get_text(" ", strip=True))
        generic = {"featured", "learn more", "read more", "next", "previous", "view more"}
        if aria:
            aria = re.sub(r"^(learn more|read|watch|listen)\s+", "", aria, flags=re.IGNORECASE)
            if aria and aria.lower() not in generic:
                return aria, 3
        if text and text.lower() not in generic:
            return text, 2
        if slug:
            return slug, 1
        return "Untitled", 0

    # --------------------------------------------------------------- extraction
    def fetch_article(self, entry: Entry) -> ArticleContent:
        text = ""
        try:
            response = self._get(entry.url)
            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup(["script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "iframe"]):
                tag.decompose()
            container = soup.find("article") or soup.find("main") or soup.find("body")
            text = self._extract_blocks(container) if container else ""
        except PolicyViolationError:
            raise
        except FetchError:
            text = ""
        if len(text) < 180:
            fallback = _html_to_text(entry.content_html) or entry.summary
            text = fallback if len(fallback) > len(text) else text
        text = text[: self.settings.max_article_chars].strip()
        return ArticleContent(
            text=text,
            title=entry.title,
            author=entry.author,
            published_at=entry.published_at,
        )

    @staticmethod
    def _extract_blocks(container: Any) -> str:
        lines: list[str] = []
        seen: set[str] = set()
        tags = container.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre"])
        for tag in tags:
            if tag.find_parent(["nav", "footer", "aside"]):
                continue
            value = clean_text(tag.get_text(" ", strip=True))
            if len(value) < 20 and tag.name not in {"h1", "h2", "h3", "h4"}:
                continue
            if value in seen:
                continue
            seen.add(value)
            if tag.name in {"h1", "h2", "h3", "h4"}:
                lines.append(f"\n## {value}")
            elif tag.name == "li":
                lines.append(f"- {value}")
            else:
                lines.append(value)
        if not lines and container:
            value = clean_text(container.get_text("\n", strip=True))
            return value
        return "\n".join(lines)
