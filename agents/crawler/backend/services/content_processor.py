"""Content cleanup, token estimation, and attributed page aggregation."""

from __future__ import annotations

import math
import re
from collections import Counter
from urllib.parse import urlsplit

_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SPACES_RE = re.compile(r"[ \t]+")
_HEADING_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)



def clean_markdown(markdown: str) -> str:
    """Remove obvious noise while preserving headings, tables, lists, and facts."""
    text = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _COMMENT_RE.sub("", text)
    text = _IMAGE_RE.sub(lambda m: m.group(1).strip(), text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = "".join(ch for ch in text if ch == "\n" or ch == "\t" or ord(ch) >= 32)

    lines: list[str] = []
    for line in text.split("\n"):
        line = _SPACES_RE.sub(" ", line).rstrip()
        if line.strip() in {"---", "***", "___"}:
            line = ""
        lines.append(line)
    text = "\n".join(lines)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def estimate_tokens(text: str) -> int:
    """A conservative local estimate for progress reporting, not billing.

    Words and punctuation are counted, then a small margin is added; this is
    deterministic and close enough for an English-prose estimate.
    """
    if not text:
        return 0
    units = re.findall(r"\w+|[^\w\s]", text, re.UNICODE)
    return max(1, math.ceil(len(units) * 1.12))


def _edge_line_indexes(lines: list[str], edge: int = 14) -> set[int]:
    return set(range(min(edge, len(lines)))) | set(
        range(max(0, len(lines) - edge), len(lines))
    )


def strip_repeated_boilerplate(
    pages: list[dict],
    *,
    min_pages: int = 3,
    ratio: float = 0.75,
) -> dict[str, str]:
    """Remove only repeated lines near page edges (nav/footer boilerplate).

    A line must appear on at least ``min_pages`` pages and ``ratio`` of pages.
    Headings, tables, and code are never removed. If removal would gut a page,
    the original cleaned page is kept.
    """
    cleaned = {
        page["url"]: clean_markdown(page.get("markdown") or page.get("text") or "")
        for page in pages
        if page.get("url")
    }
    if len(cleaned) < min_pages:
        return cleaned

    occurrences: Counter[str] = Counter()
    edge_lines: dict[str, set[int]] = {}
    for url, content in cleaned.items():
        lines = content.split("\n")
        edge_lines[url] = _edge_line_indexes(lines)
        seen: set[str] = set()
        for index in edge_lines[url]:
            line = lines[index].strip()
            if not (8 <= len(line) <= 120):
                continue
            if line.startswith(("#", "|", "`", ">", "!")):
                continue
            if re.fullmatch(r"[-*_]{3,}", line):
                continue
            key = re.sub(r"\s+", " ", line).lower()
            if key not in seen:
                occurrences[key] += 1
                seen.add(key)

    threshold = max(min_pages, math.ceil(len(cleaned) * ratio))
    common = {line for line, count in occurrences.items() if count >= threshold}
    if not common:
        return cleaned

    result: dict[str, str] = {}
    for url, content in cleaned.items():
        lines = content.split("\n")
        kept = []
        for index, line in enumerate(lines):
            key = re.sub(r"\s+", " ", line.strip()).lower()
            if index in edge_lines[url] and key in common:
                continue
            kept.append(line)
        candidate = _BLANK_LINES_RE.sub("\n\n", "\n".join(kept)).strip()
        result[url] = candidate if len(candidate) >= 120 else content
    return result


_FACT_HINT_RE = re.compile(r"[$€£₹]|\d")
_HEADING_LINE_RE = re.compile(r"(?m)^#{1,6}\s+\S")


def _block_priority(block: str, index: int) -> int:
    if _HEADING_LINE_RE.search(block):
        return 3
    if index == 0 or _FACT_HINT_RE.search(block):
        return 2
    return 1


def _select_content(body: str, cap: int) -> str:
    """Importance-aware trim: keep headings and fact-bearing blocks first.

    A naive ``body[:cap]`` keeps page intros and drops specifications that sit
    deeper in the page. This keeps headings and any block containing numbers,
    prices, or dates (in original order) before filling the rest of the budget
    with ordinary prose, so a capped page still carries its specifics.
    """
    if len(body) <= cap:
        return body
    blocks = [block.strip() for block in re.split(r"\n{2,}", body) if block.strip()]
    if not blocks:
        return body[:cap]

    scored = [(_block_priority(block, index), index, block) for index, block in enumerate(blocks)]
    chosen: list[tuple[int, str]] = []
    used = 0
    high_budget = int(cap * 0.6)
    for priority, index, block in scored:
        if priority < 2:
            continue
        length = len(block) + 2
        if used + length > high_budget and chosen:
            break
        chosen.append((index, block))
        used += length
    for priority, index, block in scored:
        if priority != 1:
            continue
        length = len(block) + 2
        if used + length > cap:
            continue
        chosen.append((index, block))
        used += length
    if not chosen:
        return body[:cap]

    chosen.sort(key=lambda item: item[0])
    text = "\n\n".join(block for _, block in chosen)
    return text[:cap].rstrip()


def select_content(body: str, cap: int) -> str:
    """Public wrapper around the importance-aware trim used by aggregation."""
    return _select_content(body, cap)


def aggregate_pages(
    pages: list[dict],
    *,
    remove_boilerplate: bool = True,
    char_cap: int = 0,
) -> str:
    """Build one attributed source document while preserving page boundaries.

    ``char_cap`` trims each page's cleaned body to that many characters before
    assembly, keeping headings and fact-bearing blocks first. It is a speed
    lever for the fast tiers: the full page text stays in the job record, only
    the model input is trimmed.
    """
    successful = [p for p in pages if p.get("error") is None and (p.get("text") or p.get("markdown"))]
    if not successful:
        return ""
    cleaned = (
        strip_repeated_boilerplate(successful)
        if remove_boilerplate and len(successful) >= 3
        else {
            page["url"]: clean_markdown(page.get("markdown") or page.get("text") or "")
            for page in successful
        }
    )
    if char_cap > 0:
        cleaned = {
            url: _select_content(body, char_cap) if len(body) > char_cap else body
            for url, body in cleaned.items()
        }

    blocks: list[str] = []
    for page in successful:
        url = page["url"]
        title = (page.get("title") or urlsplit(url).path or url).strip()
        body = cleaned.get(url, "")
        blocks.append(f"## {title}\nSource: {url}\n\n{body}".strip())
    return "\n\n---\n\n".join(blocks)

