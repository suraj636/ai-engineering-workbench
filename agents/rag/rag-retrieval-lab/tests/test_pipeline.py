from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.chunking import (  # noqa: E402
    PdfError,
    chunk_pages,
    extract_pdf_pages,
    normalize_text,
    tokenize,
)
from backend.search import rrf_fuse, sigmoid  # noqa: E402
from backend.samples import DEFAULT_QUERIES, queries_for_document  # noqa: E402
from scripts.make_sample_pdf import build_pdf  # noqa: E402


def test_normalize_and_tokenize():
    assert normalize_text("  Hello\x00   world\n\nagain ") == "Hello world again"
    assert normalize_text("Line one\n\n\nLine two", keep_paragraphs=True) == (
        "Line one\n\nLine two"
    )
    assert tokenize("What is Reciprocal Rank Fusion?") == [
        "reciprocal",
        "rank",
        "fusion",
    ]


def test_extract_pdf_pages_and_limit():
    data = build_pdf(
        [
            "Dense retrieval embeds a query and compares cosine similarity.",
            "BM25 scores exact terms using term frequency and document length.",
        ]
    )
    pages, count = extract_pdf_pages(data, max_pages=15)
    assert count == 2
    assert len(pages) == 2
    assert "Dense retrieval" in pages[0]["text"]
    assert "BM25" in pages[1]["text"]

    too_long = build_pdf(["Page text for the limit check."] * 16)
    with pytest.raises(PdfError, match="limit"):
        extract_pdf_pages(too_long, max_pages=15)


def test_extract_rejects_empty_pdf():
    data = build_pdf(["   "])
    with pytest.raises(PdfError, match="No extractable text"):
        extract_pdf_pages(data, max_pages=15)


def test_recursive_chunking_packs_sentences_with_overlap():
    sentences = [
        f"Sentence{i} covers token{i} and word{i} with clear detail for testing."
        for i in range(10)
    ]
    pages = [{"page": 3, "text": " ".join(sentences)}]
    chunks = chunk_pages(pages, chunk_words=30, overlap=10)
    assert len(chunks) == 5
    assert all(chunk["page"] == 3 for chunk in chunks)
    assert chunks[0]["word_count"] == 30
    assert chunks[0]["sentence_count"] == 3
    assert chunks[0]["paragraph_count"] == 1
    assert chunks[0]["text"] == " ".join(sentences[:3])
    assert chunks[1]["text"] == " ".join(sentences[2:5])
    assert chunks[0]["text"].split()[-10:] == chunks[1]["text"].split()[:10]
    assert all(chunk["text"].endswith("testing.") for chunk in chunks)
    assert [chunk["chunk_index"] for chunk in chunks] == [0, 1, 2, 3, 4]
    assert chunks[0]["bm25_tokens"]
    assert chunks[0]["word_start"] == 0
    assert chunks[0]["word_end"] == 30


def test_recursive_chunking_falls_back_for_long_unpunctuated_text():
    words = [f"word{i}" for i in range(30)]
    pages = [{"page": 2, "text": " ".join(words)}]
    chunks = chunk_pages(pages, chunk_words=20, overlap=5)
    assert len(chunks) == 2
    assert chunks[0]["word_count"] == 20
    assert chunks[1]["word_count"] == 15
    first_words = chunks[0]["text"].split()
    second_words = chunks[1]["text"].split()
    assert first_words[-5:] == second_words[:5]
    assert chunks[0]["sentence_count"] == 1


def test_recursive_chunking_preserves_paragraph_metadata():
    text = (
        "First paragraph has two short sentences. It ends here.\n\n"
        "Second paragraph starts fresh. It also ends here."
    )
    chunks = chunk_pages([{"page": 1, "text": text}], chunk_words=8, overlap=0)
    assert [chunk["text"] for chunk in chunks] == [
        "First paragraph has two short sentences.",
        "It ends here. Second paragraph starts fresh.",
        "It also ends here.",
    ]
    assert chunks[1]["paragraph_count"] == 2
    assert chunks[1]["sentence_count"] == 2


def test_rrf_fuse_scores_and_ranks():
    dense = [
        {"id": 1, "text": "a", "dense_score": 0.9},
        {"id": 2, "text": "b", "dense_score": 0.8},
    ]
    bm25 = [
        {"id": 2, "text": "b", "bm25_score": 4.2},
        {"id": 3, "text": "c", "bm25_score": 3.1},
    ]
    fused = rrf_fuse(dense, bm25, rrf_k=60)
    assert [item["id"] for item in fused] == [2, 1, 3]
    by_id = {item["id"]: item for item in fused}
    assert by_id[2]["rrf_score"] == pytest.approx(1 / 62 + 1 / 61)
    assert by_id[2]["dense_rank"] == 2
    assert by_id[2]["bm25_rank"] == 1
    assert by_id[1]["bm25_rank"] is None
    assert by_id[3]["dense_rank"] is None
    assert [item["rrf_rank"] for item in fused] == [1, 2, 3]


def test_sigmoid_is_bounded():
    assert sigmoid(0) == pytest.approx(0.5)
    assert 0 < sigmoid(-4) < 0.05
    assert 0.95 < sigmoid(4) < 1


def test_suggested_queries_are_document_specific():
    attention = queries_for_document("attention-is-all-you-need.pdf")
    assert len(attention) == 10
    assert any("Transformer" in query for query in attention)
    assert queries_for_document("user-upload.pdf") == DEFAULT_QUERIES
    assert len(DEFAULT_QUERIES) == 10
