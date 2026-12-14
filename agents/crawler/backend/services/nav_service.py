"""Extract a site's top-level navigation into a small, crawl-friendly outline.

The crawler follows links, so a flat depth list loses the thing a person uses
to understand a site: its menu. This module reads the homepage HTML, finds the
largest menu-like list, and records one section per top-level item with all of
its descendant links. The tree and the final Markdown both use this outline.

The heuristic is deliberately conservative. If a page has no real dropdown
menu, it returns an empty list and the crawler keeps the plain depth tree.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .url_registry import dedupe_key

_MENU_TOKEN_RE = re.compile(r"(?:^|[-_])(?:nav|menu|navbar|navigation)(?:$|[-_])", re.I)
_SKIP_SCHEMES = ("javascript:", "mailto:", "tel:", "data:", "#")
_SKIP_LABELS = {"", "home", "skip to content", "menu", "close"}


def _clean_label(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\u200b", " ")).strip()


def _inner_host(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _absolute(href: str, base_url: str) -> str:
    href = (href or "").strip()
    if not href or href.lower().startswith(_SKIP_SCHEMES):
        return ""
    if href.startswith("//"):
        href = f"{urlsplit(base_url).scheme}:{href}"
    try:
        absolute = urljoin(base_url, href)
    except ValueError:
        return ""
    parsed = urlsplit(absolute)
    if parsed.scheme not in {"http", "https"}:
        return ""
    if _inner_host(absolute) != _inner_host(base_url):
        return ""
    return absolute.split("#", 1)[0]


def _direct_anchor(li) -> Any | None:
    for child in li.children:
        if getattr(child, "name", None) == "a":
            return child
    return li.find("a")


def _top_list(container) -> Any | None:
    if getattr(container, "name", None) == "ul":
        items = [
            li
            for li in container.find_all("li", recursive=False)
            if _direct_anchor(li) is not None
        ]
        if len(items) >= 2:
            return container
    for ul in container.find_all("ul"):
        items = [
            li
            for li in ul.find_all("li", recursive=False)
            if _direct_anchor(li) is not None
        ]
        if len(items) >= 2:
            return ul
    return None


def _menu_candidates(soup: BeautifulSoup) -> list[Any]:
    seen: set[int] = set()
    candidates: list[Any] = []

    def add(element) -> None:
        if element is None or id(element) in seen:
            return
        seen.add(id(element))
        candidates.append(element)

    for tag in ("nav", "header"):
        for element in soup.find_all(tag):
            add(element)
    for element in soup.find_all(True):
        token = (
            " ".join(element.get("class") or []) + " " + (element.get("id") or "")
        ).strip()
        if token and _MENU_TOKEN_RE.search(token) and element.find("ul"):
            add(element)
    return candidates


def _candidate_score(element) -> int:
    ul = _top_list(element)
    if ul is None:
        return 0
    top = len([li for li in ul.find_all("li", recursive=False) if _direct_anchor(li)])
    links = len(element.find_all("a"))
    depth = len(list(element.parents))
    token = (
        " ".join(element.get("class") or []) + " " + (element.get("id") or "")
    ).strip()
    bonus = 2000 if _MENU_TOKEN_RE.search(token) else 0
    # Width beats depth: the outer menu owns the whole navigation, while a
    # nested column of links is only one branch of it.
    return min(links, 400) * 20 + top * 80 - depth * 8 + bonus


def extract_nav_sections(html: str, base_url: str) -> list[dict[str, Any]]:
    """Return top-level menu sections and their descendant links.

    Sections are ordered as they appear in the menu. Each link is an internal
    URL with a human label; duplicates and non-page links are removed.
    """
    if not html or not base_url:
        return []
    soup = BeautifulSoup(html, "html.parser")
    candidates = _menu_candidates(soup)
    if not candidates:
        return []

    best = max(candidates, key=_candidate_score)
    top_list = _top_list(best)
    if top_list is None:
        return []

    sections: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    seen_urls: set[str] = set()
    for li in top_list.find_all("li", recursive=False):
        anchor = _direct_anchor(li)
        if anchor is None:
            continue
        label = _clean_label(anchor.get_text(" ", strip=True))
        if not label or label.lower() in _SKIP_LABELS:
            continue
        top_url = _absolute(anchor.get("href") or "", base_url)

        links: list[dict[str, str]] = []
        link_seen: set[str] = set()
        for child in li.find_all("a"):
            child_label = _clean_label(child.get_text(" ", strip=True))
            child_url = _absolute(child.get("href") or "", base_url)
            if not child_url or not child_label or child_label.lower() in _SKIP_LABELS:
                continue
            key = dedupe_key(child_url) or child_url
            if key in link_seen:
                continue
            link_seen.add(key)
            links.append({"label": child_label[:80], "url": child_url})
        if top_url and (dedupe_key(top_url) or top_url) not in link_seen:
            links.insert(0, {"label": label[:80], "url": top_url})

        if not links:
            continue
        label_key = label.lower()
        if label_key in seen_labels:
            continue
        seen_labels.add(label_key)
        new_links = []
        for link in links:
            key = dedupe_key(link["url"]) or link["url"]
            if key in seen_urls:
                continue
            seen_urls.add(key)
            new_links.append(link)
        if not new_links:
            continue
        sections.append(
            {
                "key": slugify_label(label),
                "label": label[:80],
                "url": top_url,
                "links": new_links,
            }
        )

    # A flat nav (one link per item, no dropdowns) is already represented well
    # by the normal depth tree; only treat it as sections when one item has a
    # real submenu and there are at least two top-level groups.
    has_children = any(
        len(section["links"]) > (1 if section["url"] else 0) for section in sections
    )
    if len(sections) < 2 or not has_children:
        return []
    return sections


def slugify_label(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (label or "").lower()).strip("-")
    return slug or "section"


def _section_lookup(sections: list[dict[str, Any]]) -> dict[str, int]:
    lookup: dict[str, int] = {}
    for index, section in enumerate(sections):
        candidates = [section.get("url") or ""] + [
            link.get("url") or "" for link in section.get("links") or []
        ]
        for url in candidates:
            if url:
                lookup.setdefault(dedupe_key(url) or url, index)
    return lookup


def section_for_url(url: str, sections: list[dict[str, Any]]) -> int | None:
    """Return the menu section a URL belongs to, by exact match then prefix."""
    if not url or not sections:
        return None
    lookup = _section_lookup(sections)
    key = dedupe_key(url) or url
    if key in lookup:
        return lookup[key]

    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    host = _inner_host(url)
    best: tuple[int, int] | None = None
    for index, section in enumerate(sections):
        for link in section.get("links") or []:
            link_url = link.get("url") or ""
            if _inner_host(link_url) != host:
                continue
            link_path = urlsplit(link_url).path.rstrip("/")
            if not link_path or not path.startswith(f"{link_path}/"):
                continue
            score = len(link_path)
            if best is None or score > best[0]:
                best = (score, index)
    return best[1] if best else None


def order_for_url(url: str, sections: list[dict[str, Any]]) -> int:
    """Menu order of a URL inside its section; large when it is not listed."""
    if not url or not sections:
        return 10_000
    key = dedupe_key(url) or url
    for index, section in enumerate(sections):
        for order, link in enumerate(section.get("links") or []):
            if (dedupe_key(link.get("url") or "") or link.get("url")) == key:
                return order
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    host = _inner_host(url)
    best: tuple[int, int] | None = None
    for section in sections:
        for order, link in enumerate(section.get("links") or []):
            link_url = link.get("url") or ""
            if _inner_host(link_url) != host:
                continue
            link_path = urlsplit(link_url).path.rstrip("/")
            if link_path and path.startswith(f"{link_path}/"):
                score = len(link_path)
                if best is None or score > best[0]:
                    best = (score, order)
    return best[1] if best else 10_000


def label_for_url(url: str, sections: list[dict[str, Any]]) -> str:
    """Human menu label for a URL, or an empty string when it is not listed."""
    if not url or not sections:
        return ""
    key = dedupe_key(url) or url
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    host = _inner_host(url)
    best: tuple[int, str] | None = None
    for section in sections:
        for link in section.get("links") or []:
            link_url = link.get("url") or ""
            if (dedupe_key(link_url) or link_url) == key:
                return link.get("label") or ""
            if _inner_host(link_url) != host:
                continue
            link_path = urlsplit(link_url).path.rstrip("/")
            if link_path and path.startswith(f"{link_path}/"):
                score = len(link_path)
                if best is None or score > best[0]:
                    best = (score, link.get("label") or "")
    return best[1] if best else ""
