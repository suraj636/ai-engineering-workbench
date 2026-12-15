"""First-run starter paper library downloaded from arXiv.

The three source papers are larger than the 15-page starter limit, so the RAG
and LoRA PDFs are saved as 15-page excerpts. The files live under the
git-ignored data directory; the application still works if the network is
unavailable.
"""
from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from . import config

SAMPLE_DIR = config.DATA_DIR / "samples"
MANIFEST_PATH = SAMPLE_DIR / "manifest.json"

DEFAULT_QUERIES = [
    "What is the main contribution of this document?",
    "What problem does this document try to solve?",
    "What method or approach is proposed?",
    "What datasets or experiments are used?",
    "What are the key results?",
    "What are the limitations?",
    "How does the approach work step by step?",
    "What related work is discussed?",
    "What conclusions does the document draw?",
    "Which key terms or definitions should I know?",
]

SAMPLE_SPECS = [
    {
        "id": "attention",
        "short": "ATTENTION",
        "title": "Attention Is All You Need",
        "authors": "Vaswani et al. · 2017",
        "reason": "The transformer architecture",
        "filename": "attention-is-all-you-need.pdf",
        "url": "https://arxiv.org/pdf/1706.03762",
        "source_pages": 15,
        "queries": [
            "What problem does the Transformer architecture solve?",
            "How does scaled dot-product attention work?",
            "Why does multi-head attention help?",
            "What are the encoder and decoder stacks made of?",
            "How are positional encodings used?",
            "How many attention heads are in the base model?",
            "What training data and optimizer were used?",
            "What BLEU scores did the model achieve?",
            "How does self-attention compare with recurrent layers?",
            "What do the ablation studies show?",
        ],
    },
    {
        "id": "rag",
        "short": "RAG",
        "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
        "authors": "Lewis et al. · 2020",
        "reason": "Dense retrieval + generation",
        "filename": "retrieval-augmented-generation.pdf",
        "url": "https://arxiv.org/pdf/2005.11401",
        "source_pages": 19,
        "queries": [
            "How does retrieval-augmented generation combine retrieval and generation?",
            "What retriever and document index are used?",
            "What is the difference between RAG-Sequence and RAG-Token?",
            "How does RAG handle open-domain question answering?",
            "What datasets are used for evaluation?",
            "How does RAG compare with closed-book generation?",
            "How are retrieved documents marginalized over?",
            "What results are reported on Natural Questions?",
            "What are the limitations of the approach?",
            "What does the paper say about factual accuracy?",
        ],
    },
    {
        "id": "lora",
        "short": "LORA",
        "title": "LoRA: Low-Rank Adaptation of Large Language Models",
        "authors": "Hu et al. · 2021",
        "reason": "Parameter-efficient fine-tuning",
        "filename": "lora-fine-tuning.pdf",
        "url": "https://arxiv.org/pdf/2106.09685",
        "source_pages": 26,
        "queries": [
            "What problem does LoRA solve for large language models?",
            "How does low-rank adaptation change the weight matrices?",
            "How many trainable parameters does LoRA add?",
            "What rank is used in the experiments?",
            "How is LoRA initialized?",
            "Does LoRA add inference latency?",
            "How does LoRA compare with full fine-tuning?",
            "Which models and tasks are evaluated?",
            "Can LoRA weights be merged into the base model?",
            "What limitations does the paper report?",
        ],
    },
]

_SAMPLES: list[dict] = []


def _save_pdf(target: Path, data: bytes, max_pages: int) -> tuple[int, int]:
    """Validate PDF bytes and save at most max_pages pages. Returns (pages, source_pages)."""
    reader = PdfReader(io.BytesIO(data))
    source_pages = len(reader.pages)
    if source_pages == 0:
        raise ValueError("downloaded PDF has no pages")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    if source_pages > max_pages:
        writer = PdfWriter()
        for page in reader.pages[:max_pages]:
            writer.add_page(page)
        with part.open("wb") as handle:
            writer.write(handle)
    else:
        part.write_bytes(data)
    part.replace(target)
    return min(source_pages, max_pages), source_pages


def _download(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "RAG-Hybrid-Search/1.0 (local portfolio demo)"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read()
    if not data.startswith(b"%PDF"):
        raise ValueError("URL did not return a PDF")
    return data


def ensure_samples(max_pages: int | None = None) -> list[dict]:
    global _SAMPLES
    max_pages = max_pages or config.MAX_PAGES
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    available: list[dict] = []
    manifest: dict = {}
    if MANIFEST_PATH.exists():
        try:
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    for spec in SAMPLE_SPECS:
        target = SAMPLE_DIR / spec["filename"]
        source_pages = 0
        try:
            if not target.exists():
                print(f"Downloading starter paper: {spec['title']} ...", flush=True)
                data = _download(spec["url"])
                pages, source_pages = _save_pdf(target, data, max_pages)
                print(
                    f"Saved {target.name}: {pages} pages"
                    + (f" (excerpt from {source_pages})" if source_pages > pages else ""),
                    flush=True,
                )
            else:
                reader = PdfReader(str(target))
                pages = len(reader.pages)
                source_pages = int(
                    manifest.get(spec["id"], {}).get(
                        "source_pages", spec.get("source_pages", pages)
                    )
                )
                if pages > max_pages:
                    data = target.read_bytes()
                    pages, source_pages = _save_pdf(target, data, max_pages)
                print(f"Starter paper ready: {target.name} ({pages} pages)", flush=True)
            manifest[spec["id"]] = {
                "pages": pages,
                "source_pages": source_pages,
                "excerpt": source_pages > pages,
            }
        except Exception as exc:
            print(f"Could not prepare starter paper {spec['id']}: {exc}", flush=True)
            continue

        available.append(
            {
                "id": spec["id"],
                "short": spec["short"],
                "title": spec["title"],
                "authors": spec["authors"],
                "reason": spec["reason"],
                "filename": spec["filename"],
                "pages": pages,
                "source_pages": source_pages,
                "excerpt": source_pages > pages,
                "queries": list(spec.get("queries") or DEFAULT_QUERIES),
            }
        )

    try:
        MANIFEST_PATH.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass
    _SAMPLES = available
    return list(_SAMPLES)


def list_samples() -> list[dict]:
    return [dict(item) for item in _SAMPLES]


def sample_path(sample_id: str) -> Path | None:
    for item in _SAMPLES:
        if item["id"] == sample_id:
            path = SAMPLE_DIR / item["filename"]
            return path if path.exists() else None
    return None


def queries_for_document(filename: str) -> list[str]:
    """Curated queries for a starter paper, otherwise generic document prompts."""
    for spec in SAMPLE_SPECS:
        if spec["filename"] == filename:
            return list(spec.get("queries") or DEFAULT_QUERIES)
    return list(DEFAULT_QUERIES)
