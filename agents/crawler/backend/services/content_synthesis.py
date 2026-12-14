"""Deterministic page-content synthesis: crawl output -> one clean Markdown file.

No model calls. Each page is cleaned and filtered, near-duplicate sentences are
dropped across the whole site, headings are normalized under per-page sections,
and pages are assembled in homepage-navigation order with source attribution.
"""

from __future__ import annotations

import re

from .content_processor import (
    _HEADING_RE,
    clean_markdown,
    select_content,
    strip_repeated_boilerplate,
)
from .nav_service import order_for_url, section_for_url

_JUNK_LINE_RE = re.compile(
    r"^(?:cookie|we use cookies|by (?:clicking|using)|accept(?: all)?|"
    r"allow (?:all )?cookies|manage (?:cookie|preferences)|subscribe|"
    r"sign\s?in|log\s?in|create (?:an )?account|share (?:this|via)|follow us|"
    r"all rights reserved|privacy policy|terms (?:of|&) (?:use|service)|"
    r"cookie policy|advertisement|skip to (?:main )?content|back to top|"
    r"read more|learn more|view all|see all|newsletter|enter your email)\b",
    re.IGNORECASE,
)
_LINK_ONLY_LINE_RE = re.compile(
    r"^(?:[-*•·]\s*)?\[+[^\]]*\]\([^)]*\)(?:\s*[|·/-]\s*\[+[^\]]*\]\([^)]*\))*$"
)
_LIST_ITEM_RE = re.compile(r"^\s*[-*•·]\s")
_TABLE_LINE_RE = re.compile(r"^\s*\|")
_SENTENCE_FALLBACK_RE = re.compile(r"(?<=[.!?])\s+")


def sentence_split(text: str) -> list[str]:
    """Sentence split via NLTK when available, with a regex fallback."""
    try:
        from nltk.tokenize import sent_tokenize

        return sent_tokenize(text)
    except Exception:  # nltk/punkt missing or offline: regex is good enough here
        parts = _SENTENCE_FALLBACK_RE.split(text)
        return [part for part in parts if part.strip()]


def _norm_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _is_menu(block: str) -> bool:
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if not lines:
        return True
    linkish = sum(
        1
        for line in lines
        if _LINK_ONLY_LINE_RE.match(line) or _LIST_ITEM_RE.match(line)
    )
    return linkish / len(lines) >= 0.6


def _strip_leading_links(block: str) -> str:
    """A banner link above real prose should not drag the block in."""
    lines = block.splitlines()
    changed = False
    while lines and _LINK_ONLY_LINE_RE.match(lines[0].strip()):
        lines.pop(0)
        changed = True
    return "\n".join(lines) if changed else block


def _uppercase_ratio(text: str) -> float:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for char in letters if char.isupper()) / len(letters)


_LINK_TOKEN_RE = re.compile(r"!?\[[^\]]*\]\([^)]*\)")
_CTA_LINE_RE = re.compile(
    r"^(?:learn more|read more|get started|book a demo|request a demo|"
    r"contact us|download(?: now)?|watch(?: now| video)?|explore|view all|see all)\b",
    re.IGNORECASE,
)


def _is_link_only_line(line: str) -> bool:
    """A line made of links and bullets only (nav menus, banner images)."""
    stripped = _LINK_TOKEN_RE.sub("", line)
    stripped = re.sub(r"[*\-•·|>#\[\]()!:.,;+\s]", "", stripped)
    return line.strip().startswith(("*", "-", "•", "·", "[")) and len(stripped) < 3


def _is_promo_line(line: str) -> bool:
    words = line.split()
    if not words:
        return True
    if _CTA_LINE_RE.match(line):
        return True
    if len(words) < 6:
        # Keep short lines only when they carry a fact or introduce a list.
        if re.search(r"\d|[$€£₹@]|:$", line):
            return False
        if _LIST_ITEM_RE.match(line) or _TABLE_LINE_RE.match(line):
            return False
        return True
    return _uppercase_ratio(line) >= 0.85


def _filter_lines(body: str) -> tuple[str, int]:
    """Remove per-line chrome that block-level filtering cannot isolate."""
    kept: list[str] = []
    dropped = 0
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            kept.append("")
            continue
        if _JUNK_LINE_RE.match(stripped):
            dropped += 1
            continue
        if _is_link_only_line(stripped):
            dropped += 1
            continue
        if _is_promo_line(stripped):
            dropped += 1
            continue
        kept.append(line.rstrip())
    return "\n".join(kept), dropped


def _looks_like_short_stack(block: str) -> bool:
    """Stacks of short unpunctuated lines are promo cards, not prose."""
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) < 3:
        return False
    if any(_LIST_ITEM_RE.match(line) or _TABLE_LINE_RE.match(line) for line in lines):
        return False
    if any(len(line.split()) > 8 for line in lines):
        return False
    return not any(re.search(r"[.!?]$", line) for line in lines)


def _keep_block(block: str) -> bool:
    stripped = block.strip()
    if not stripped:
        return False
    if _HEADING_RE.match(stripped):
        return True
    first_line = stripped.splitlines()[0]
    if _JUNK_LINE_RE.match(first_line):
        return False
    if _looks_like_short_stack(stripped):
        return False
    if _is_menu(stripped):
        return False
    # Drop tiny fragments unless they are list items or table rows.
    if len(stripped) < 24 and not (_LIST_ITEM_RE.match(stripped) or _TABLE_LINE_RE.match(stripped)):
        return False
    return True


def _normalize_heading(block: str, min_level: int = 3) -> str:
    """Internal headings sit under a page heading; keep their hierarchy."""

    def bump(match: re.Match[str]) -> str:
        hashes = match.group(1)
        level = max(min_level, len(hashes))
        return f"{'#' * level} {match.group(2).strip()}"

    return re.sub(r"(?m)^([#]+)\s+(.+)$", bump, block)


def _dedupe_prose(block: str, seen: set[str]) -> str:
    """Drop sentences already seen anywhere else on the site."""
    if _TABLE_LINE_RE.search(block):
        return block
    sentences = sentence_split(block)
    kept = []
    changed = False
    for sentence in sentences:
        key = _norm_text(sentence)
        if key and key in seen:
            changed = True
            continue
        if key:
            seen.add(key)
        kept.append(sentence.strip())
    if not kept:
        return ""
    if not changed:
        return block
    return " ".join(kept)


def _drop_leading_title(blocks: list[str], title: str) -> list[str]:
    """A page's own H1 would duplicate its section heading."""
    title_norm = _norm_text(title)
    if (
        blocks
        and len(blocks[0].splitlines()) == 1
        and _HEADING_RE.match(blocks[0])
    ):
        heading_norm = _norm_text(re.sub(r"^#+\s+", "", blocks[0]))
        if title_norm and (title_norm in heading_norm or heading_norm in title_norm):
            blocks = blocks[1:]
    return blocks


def _separate_headings(body: str) -> str:
    """Ensure heading lines are their own blocks even without blank lines."""
    body = re.sub(r"(?m)(?<=\S)\n(?=#{1,6}\s)", "\n\n", body)
    body = re.sub(r"(?m)^(#{1,6}\s+[^\n]*)\n(?!\n)", r"\1\n\n", body)
    return body


def _nav_sections_from_pages(pages: list[dict]) -> list[dict]:
    for page in pages:
        if int(page.get("depth", 0) or 0) == 0 and page.get("nav_sections"):
            return page["nav_sections"]
    return []


def _group_order(page: dict, nav_sections: list[dict]) -> int:
    if not nav_sections or int(page.get("depth", 0) or 0) == 0:
        return -1
    section = section_for_url(page.get("url") or page.get("final_url") or "", nav_sections)
    return len(nav_sections) if section is None else section


def _outline_item(title: str, url: str) -> str:
    safe_title = re.sub(r"[\[\]]", "(", (title or url).strip())
    return f"  - [{safe_title}]({url})"


def synthesize_knowledgebase(
    pages: list[dict],
    *,
    char_cap: int = 0,
) -> tuple[str, dict[str, int]]:
    """Assemble filtered page content into attributed Markdown sections.

    When the homepage exposes a top-level menu, pages are grouped by that menu
    and the document gains a clickable site map: ``## Section`` followed by
    ``### Page`` and its cleaned content. Sites without a detectable menu keep
    the flat per-page ``## Page`` format.
    """
    stats = {
        "pages_used": 0,
        "filtered_blocks": 0,
        "filtered_lines": 0,
        "duplicate_sentences": 0,
        "characters": 0,
    }
    if not pages:
        return "", stats

    nav_sections = _nav_sections_from_pages(pages)
    grouped = bool(nav_sections)
    cleaned = (
        strip_repeated_boilerplate(pages)
        if len(pages) >= 3
        else {
            page["url"]: clean_markdown(page.get("markdown") or page.get("text") or "")
            for page in pages
        }
    )

    ordered_pages = list(enumerate(pages))
    if grouped:
        ordered_pages.sort(
            key=lambda item: (
                _group_order(item[1], nav_sections),
                order_for_url(
                    item[1].get("url") or item[1].get("final_url") or "",
                    nav_sections,
                ),
                item[0],
            )
        )

    seen_sentences: set[str] = set()
    grouped_sections: dict[int | None, list[tuple[int, str]]] = {}
    sections: list[str] = []
    for page_index, page in ordered_pages:
        del page_index
        if page.get("error") is not None:
            continue
        url = page.get("url") or page.get("final_url") or ""
        body = cleaned.get(url, "").strip()
        if not body:
            continue
        if char_cap > 0 and len(body) > char_cap:
            body = select_content(body, char_cap)

        body = _separate_headings(body)
        body, dropped_lines = _filter_lines(body)
        stats["filtered_lines"] += dropped_lines
        title = re.sub(r"\s+", " ", (page.get("title") or url)).strip()
        blocks = [block.strip() for block in re.split(r"\n{2,}", body) if block.strip()]
        blocks = _drop_leading_title(blocks, title)

        kept: list[str] = []
        for block in blocks:
            block = _strip_leading_links(block)
            if not _keep_block(block):
                stats["filtered_blocks"] += 1
                continue
            block = _normalize_heading(block, min_level=4 if grouped else 3)
            deduped = _dedupe_prose(block, seen_sentences)
            if not deduped.strip():
                stats["duplicate_sentences"] += 1
                continue
            kept.append(deduped)

        if not kept:
            # Keep the page in the structure even when the extractor found no
            # prose (common for image-only landing pages or link hubs). This
            # makes coverage honest instead of silently dropping a URL.
            kept = ["_No extractable body text was found on this page._"]
        stats["pages_used"] += 1
        stats["characters"] += sum(len(block) for block in kept)
        heading = "###" if grouped else "##"
        page_section = f"{heading} {title}\nSource: {url}\n\n" + "\n\n".join(kept)
        if not grouped:
            sections.append(page_section)
            continue
        group = section_for_url(url, nav_sections)
        if int(page.get("depth", 0) or 0) == 0:
            group = -1
        grouped_sections.setdefault(group, []).append(
            (order_for_url(url, nav_sections), page_section)
        )

    if not grouped:
        return "\n\n".join(sections), stats

    groups: list[tuple[int | None, str]] = []
    if -1 in grouped_sections:
        groups.append((-1, "Home"))
    for index, section in enumerate(nav_sections):
        groups.append((index, section.get("label") or "Section"))
    if None in grouped_sections:
        groups.append((None, "Other pages"))

    outline = ["## Site map", ""]
    body_sections: list[str] = []
    for group_key, label in groups:
        page_sections = grouped_sections.get(group_key, [])
        count = len(page_sections)
        outline.append(f"- **{label}** — {count} page{'s' if count != 1 else ''}")
        for _, page_section in sorted(page_sections):
            first_line = page_section.splitlines()[0]
            page_title = re.sub(r"^#+\s+", "", first_line)
            source_line = next(
                (
                    line
                    for line in page_section.splitlines()
                    if line.startswith("Source: ")
                ),
                "Source: ",
            )
            outline.append(_outline_item(page_title, source_line[8:].strip()))
        if page_sections:
            body_sections.append(
                f"## {label}\n\n"
                + "\n\n".join(section for _, section in sorted(page_sections))
            )

    return "\n\n".join(["\n".join(outline), *body_sections]), stats
