"""PDF text extraction, recursive chunking, and BM25 tokenization."""
from __future__ import annotations

import re
import unicodedata
from io import BytesIO

from pypdf import PdfReader

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SENTENCE_END_RE = re.compile(r"([.!?][\"')\]]?)\s+(?=[A-Z0-9(\[\"'])")
_PARAGRAPH_RE = re.compile(r"\n\s*\n+")
_ABBREVIATIONS = {
    "al", "approx", "cf", "dr", "e.g", "eq", "eqs", "etc", "fig", "figs",
    "i.e", "jr", "mr", "mrs", "ms", "no", "nos", "ref", "refs", "resp",
    "sec", "secs", "sr", "st", "vs",
}
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can",
    "could", "did", "do", "does", "for", "from", "had", "has", "have", "he",
    "her", "here", "him", "his", "how", "i", "if", "in", "into", "is", "it",
    "its", "me", "my", "no", "not", "of", "on", "or", "our", "out", "she",
    "so", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "to", "too", "up", "us", "was", "we", "were",
    "what", "when", "where", "which", "who", "why", "will", "with", "would",
    "you", "your",
}

CHUNK_STRATEGY = "recursive"
CHUNK_STRATEGY_DETAIL = (
    "recursive sentence packing per page (paragraph -> sentence -> word fallback), "
    "with sentence-boundary overlap"
)


class PdfError(ValueError):
    """Raised when a PDF cannot be used for indexing."""


def normalize_text(text: str | None, keep_paragraphs: bool = False) -> str:
    """Normalize PDF text; optionally preserve blank-line paragraph breaks."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u00ad", "").replace("\x00", " ")
    # Rejoin words split by a hyphenated line break before collapsing whitespace.
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    if keep_paragraphs:
        text = re.sub(r"[ \t\f\v]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        # PDF line wraps are single newlines; blank lines mark real paragraphs.
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
        return text.strip()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    """Lowercase lexical tokens for BM25 (stopwords removed)."""
    return [
        token
        for token in _TOKEN_RE.findall((text or "").lower())
        if len(token) > 1 and token not in _STOPWORDS
    ]


def _split_paragraphs(text: str) -> list[str]:
    return [part.strip() for part in _PARAGRAPH_RE.split(text) if part.strip()]


def _ends_with_abbreviation(text: str) -> bool:
    match = re.search(r"([A-Za-z][A-Za-z.]{0,5})\.$", text.strip())
    if not match:
        return False
    return match.group(1).lower().rstrip(".") in _ABBREVIATIONS


def _split_sentences(paragraph: str) -> list[str]:
    """Split on sentence punctuation while keeping common abbreviations intact."""
    sentences: list[str] = []
    start = 0
    for match in _SENTENCE_END_RE.finditer(paragraph):
        end = match.end(1)
        candidate = paragraph[start:end].strip()
        if not candidate or _ends_with_abbreviation(candidate):
            continue
        sentences.append(candidate)
        start = match.end()
    tail = paragraph[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences or [paragraph.strip()]


def _page_units(text: str, chunk_words: int, overlap: int) -> list[dict]:
    """Build sentence-level units, splitting oversized sentences by words."""
    units: list[dict] = []
    word_cursor = 0
    for paragraph_index, paragraph in enumerate(_split_paragraphs(text)):
        sentence_cursor = word_cursor
        for sentence_index, sentence in enumerate(_split_sentences(paragraph)):
            sentence_words = sentence.split()
            if not sentence_words:
                continue
            fallback = len(sentence_words) > chunk_words
            step = max(1, chunk_words - overlap)
            start = 0
            while start < len(sentence_words):
                end = min(len(sentence_words), start + chunk_words)
                part = " ".join(sentence_words[start:end]).strip()
                units.append(
                    {
                        "text": part,
                        "paragraph": paragraph_index,
                        "sentence": sentence_index,
                        "word_start": sentence_cursor + start,
                        "word_end": sentence_cursor + end,
                        "words": end - start,
                        "forced": fallback,
                    }
                )
                if end >= len(sentence_words):
                    break
                start += step
            sentence_cursor += len(sentence_words)
        word_cursor = sentence_cursor
    return units


def chunk_pages(
    pages: list[dict],
    chunk_words: int = 110,
    overlap: int = 24,
) -> list[dict]:
    """Pack sentences from each page into recursive, sentence-aligned chunks.

    The hierarchy is paragraph -> sentence -> word fallback. A chunk never
    crosses a page boundary, and the next chunk carries trailing whole
    sentences while they fit inside the overlap budget.
    """
    if chunk_words <= 0:
        raise ValueError("chunk_words must be positive")
    overlap = max(0, min(overlap, chunk_words - 1))

    chunks: list[dict] = []
    chunk_index = 0
    for page in pages:
        page_number = int(page.get("page", 0))
        text = normalize_text(page.get("text", ""), keep_paragraphs=True)
        if not text:
            continue
        units = _page_units(text, chunk_words, overlap)
        if not units:
            continue

        start = 0
        previous_end = 0
        while start < len(units):
            end = start
            words = 0
            while end < len(units):
                unit_words = units[end]["words"]
                if words and words + unit_words > chunk_words:
                    break
                words += unit_words
                end += 1

            # The overlap carry filled the whole chunk because the next unit
            # did not fit. Drop the overlap instead of emitting a duplicate.
            if end <= previous_end:
                start = previous_end
                continue

            selected = units[start:end]
            chunk_text = " ".join(unit["text"] for unit in selected).strip()
            tokens = tokenize(chunk_text)
            if tokens:
                chunks.append(
                    {
                        "chunk_index": chunk_index,
                        "page": page_number,
                        "text": chunk_text,
                        "word_start": selected[0]["word_start"],
                        "word_end": selected[-1]["word_end"],
                        "word_count": sum(unit["words"] for unit in selected),
                        "char_count": len(chunk_text),
                        "sentence_count": len(
                            {
                                (unit["paragraph"], unit["sentence"])
                                for unit in selected
                            }
                        ),
                        "paragraph_count": len(
                            {unit["paragraph"] for unit in selected}
                        ),
                        "bm25_tokens": tokens,
                    }
                )
                chunk_index += 1

            previous_end = end
            if end >= len(units):
                break

            # Carry whole trailing sentences into the next chunk. A sentence
            # longer than the overlap budget is left behind, never split here.
            next_start = end
            if not selected[-1]["forced"]:
                carry_words = 0
                cursor = end - 1
                while (
                    cursor >= start
                    and carry_words + units[cursor]["words"] <= overlap
                ):
                    carry_words += units[cursor]["words"]
                    cursor -= 1
                if cursor + 1 > start:
                    next_start = cursor + 1
            if next_start <= start:
                next_start = start + 1
            start = next_start

    return chunks


def extract_pdf_pages(data: bytes, max_pages: int) -> tuple[list[dict], int]:
    """Read a PDF, enforce the page ceiling, and return page text."""
    if not data:
        raise PdfError("The uploaded file is empty.")
    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:  # pypdf raises several parser-specific errors
        raise PdfError("Could not read that file as a PDF.") from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise PdfError("Encrypted PDFs are not supported.") from exc
        if not decrypted:
            raise PdfError("Encrypted PDFs are not supported.")

    page_count = len(reader.pages)
    if page_count == 0:
        raise PdfError("That PDF has no pages.")
    if page_count > max_pages:
        raise PdfError(
            f"That PDF has {page_count} pages; the limit for this starter is {max_pages}."
        )

    pages: list[dict] = []
    total_words = 0
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            raw = page.extract_text() or ""
        except Exception:
            raw = ""
        cleaned = normalize_text(raw, keep_paragraphs=True)
        total_words += len(cleaned.split())
        pages.append({"page": page_number, "text": cleaned})

    if total_words < 5:
        raise PdfError(
            "No extractable text found. Scanned/image-only PDFs need OCR first."
        )
    return pages, page_count
