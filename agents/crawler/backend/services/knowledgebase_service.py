"""Markdown finalization: exactly one H1, stable source attribution.

The synthesis step already filtered and merged page content; this module only
enforces document-level invariants (single title, complete source list) and
cleans up whitespace. It makes no model calls.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

_FENCE_RE = re.compile(r"^\s*```(?:markdown|md)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)
_SOURCES_RE = re.compile(r"(?ms)^##\s+Sources\s*$\n?.*?(?=^##\s+|\Z)")
_BLANK_RE = re.compile(r"\n{3,}")
_H1_RE = re.compile(r"(?m)^#\s+\S")


def document_host(homepage: str) -> str:
    host = (urlsplit(homepage).hostname or "website").lower()
    return host[4:] if host.startswith("www.") else host


def _strip_outer_fence(text: str) -> str:
    candidate = (text or "").strip()
    match = _FENCE_RE.match(candidate)
    if match:
        return match.group(1).strip()
    return candidate


def _normalize(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return _BLANK_RE.sub("\n\n", text).strip()


def source_links(pages: list[dict[str, Any]], homepage: str) -> list[tuple[str, str]]:
    seen: set[str] = set()
    links: list[tuple[str, str]] = []
    for page in pages:
        if page.get("error") is not None:
            continue
        url = (page.get("final_url") or page.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        title = (page.get("title") or urlsplit(url).path or url).strip()
        links.append((title, url))
    if not links and homepage:
        links.append((document_host(homepage), homepage))
    return links


def finalize_markdown(
    markdown: str,
    *,
    homepage: str,
    pages: list[dict[str, Any]],
) -> str:
    """Guarantee one H1 and one complete traceability section."""
    text = _normalize(_strip_outer_fence(markdown))
    if not text:
        return ""

    lines = text.split("\n")
    first_content = next((line for line in lines if line.strip()), "")
    if not first_content.startswith("# "):
        text = f"# Knowledgebase: {document_host(homepage)}\n\n{text}"

    # Keep exactly one H1. Extra H1s are demoted rather than deleted.
    h1_seen = False
    fixed: list[str] = []
    for line in text.split("\n"):
        if re.match(r"^#\s+\S", line):
            if h1_seen:
                line = "#" + line
            else:
                h1_seen = True
        fixed.append(line)
    text = _normalize("\n".join(fixed))

    text = _SOURCES_RE.sub("", text).strip()
    links = source_links(pages, homepage)
    if links:
        source_block = ["## Sources", ""]
        for title, url in links:
            safe_title = title.replace("[", "(").replace("]", ")")
            source_block.append(f"- [{safe_title}]({url})")
        text = f"{text}\n\n" + "\n".join(source_block)
    return _normalize(text)
