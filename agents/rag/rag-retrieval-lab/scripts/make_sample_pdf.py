"""Create a small practice PDF for the RAG Retrieval Lab.

No third-party PDF writer is needed; this writes a minimal valid PDF 1.4 file
with Helvetica text so reviewers can test the ingest pipeline immediately.

Usage:
    python scripts/make_sample_pdf.py
    python scripts/make_sample_pdf.py --pages 16 --out temp/huge.pdf
"""
from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "samples" / "hybrid-retrieval-notes.pdf"

PAGES = [
    """Hybrid Retrieval Field Notes
A practical guide to dense embeddings, BM25, reciprocal rank fusion, and reranking.

Retrieval-augmented generation starts with a simple problem: find the passages that answer a question before a language model writes an answer. A dense retriever embeds the query into the same vector space as every chunk and returns the nearest vectors by cosine similarity. This captures paraphrases well: a question about "time off" can match a passage about "annual leave" even when the words are different. Dense retrieval is less reliable for exact names, product codes, error messages, and rare terms that were not well represented during embedding training.

A lexical retriever such as BM25 scores documents using term frequency, inverse document frequency, and document length normalization. It is fast, interpretable, and very good at matching exact terms. BM25 does not understand synonyms by itself, so it complements dense retrieval instead of replacing it. The two methods make different mistakes, and that is exactly why hybrid retrieval works.""",

    """Chunking and Metadata
Before retrieval, a long PDF has to become small units of meaning called chunks. A fixed-size word window is easy to reason about: this studio uses overlapping windows on each page. Overlap keeps a sentence that crosses a boundary readable in at least one neighboring chunk.

Every chunk keeps metadata next to its vector. The payload stores the source filename, page number, chunk index, character and word counts, and the tokenized lexical terms used by BM25. Qdrant stores the dense vector and payload together. BM25 is rebuilt from those stored payloads, so the lexical index can be reconstructed after a restart without re-uploading the PDF.

Page numbers matter for trust. When the system cites page three, a reader can open the PDF and verify the claim. Chunk indexes help engineers debug why a particular passage was retrieved and which rank it held in each mode.""",

    """Reciprocal Rank Fusion
Reciprocal rank fusion, or RRF, combines several ranked lists without needing their scores to share a scale. Cosine similarity lives between minus one and one, while BM25 scores are unbounded. Adding those raw numbers directly would be arbitrary. RRF only uses the rank of each item in each list.

For a document d and retriever i, the fused score is the sum of 1 divided by (k + rank_i(d)). The constant k is commonly set to 60. A document ranked first by dense retrieval contributes 1/61, and a document ranked third by BM25 contributes 1/63. If a chunk appears near the top of both lists, it receives two contributions and rises to the top of the fused list. RRF is robust, simple, and a strong baseline for hybrid search.

In this studio, dense retrieval returns up to 20 candidates and BM25 returns up to 20 candidates. RRF merges them, preserves both ranks on every chunk, and exposes the fused score so you can see why a chunk moved.""",

    """Reranking with a Cross-Encoder
First-stage retrieval is optimized for recall. It casts a wide net so the right passage is somewhere in the candidate pool. A reranker is a second stage optimized for precision. A cross-encoder reads the query and each candidate together as one input and produces a relevance score for that pair.

Because cross-encoders run a transformer forward pass for every candidate, they are slower than dot products over precomputed vectors. That is why a practical pipeline reranks only the top 20 candidates instead of every chunk in the document. The reranker can fix ranking mistakes made by dense search alone and can also improve a fused RRF list.

Two reranked modes are exposed in the console. Dense plus rerank takes the dense candidate pool and re-orders it with the cross-encoder. Hybrid plus rerank takes the RRF fused candidates and then re-orders them. The BM25-only mode sits between them so the lexical contribution is visible. Comparing all five modes makes the effect of each stage visible.""",

    """Evaluation and Practical Advice
Look at the actual chunks, not only the top-one answer. A retrieval system can look correct on one query and fail on a paraphrase, an exact identifier, or a question that spans two pages. Start with a small set of realistic questions, then inspect which mode puts the right passage at rank one and how many relevant chunks appear in the top five.

Use dense retrieval when users ask conceptual questions in natural language. Use BM25 when exact words, codes, or names matter. Use hybrid RRF when queries mix both styles. Add a reranker when the candidate pool is good but the ordering is noisy, and compare latency against the quality gain. On CPU, reranking twenty candidates is measurable but still practical for a local notebook or portfolio demo.

Finally, keep the pipeline honest. This starter retrieves chunks only; it does not generate an answer. That boundary makes it easier to judge retrieval quality before adding a generator model on top.""",
]


def escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(pages: list[str]) -> bytes:
    objects: dict[int, bytes] = {}
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    page_ids: list[int] = []
    for index, page_text in enumerate(pages):
        page_id = 4 + index * 2
        content_id = page_id + 1
        page_ids.append(page_id)

        lines: list[str] = []
        for raw_line in page_text.splitlines():
            if not raw_line.strip():
                lines.append("")
            else:
                lines.extend(textwrap.wrap(raw_line, width=88) or [""])
        body = ["BT", "/F1 11 Tf", "56 760 Td", "14 TL"]
        for line in lines:
            body.append(f"({escape_pdf_text(line)}) Tj T*")
        body.append("ET")
        stream = "\n".join(body).encode("latin-1", errors="replace")

        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )

    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    max_id = max(objects)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for obj_id in range(1, max_id + 1):
        offsets[obj_id] = len(out)
        out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        out.extend(objects[obj_id])
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {max_id + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for obj_id in range(1, max_id + 1):
        out.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--pages", type=int, default=len(PAGES))
    args = parser.parse_args()

    if args.pages <= len(PAGES):
        pages = PAGES[: args.pages]
    else:
        pages = list(PAGES)
        while len(pages) < args.pages:
            pages.append(f"Overflow test page {len(pages) + 1}.\nAdditional text for the page-limit check.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(build_pdf(pages))
    print(f"wrote {args.out} ({len(pages)} pages, {args.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
