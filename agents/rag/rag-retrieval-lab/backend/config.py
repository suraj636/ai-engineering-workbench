"""Configuration for the RAG hybrid-search studio."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("RAG_DATA_DIR", str(ROOT / "data")))
QDRANT_PATH = DATA_DIR / "qdrant"
FRONTEND_DIR = ROOT / "frontend"

COLLECTION_NAME = os.getenv("RAG_COLLECTION", "rag_chunks")

# Open-source models. Override with env vars if you want to swap them.
EMBED_MODEL = os.getenv("RAG_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
RERANK_MODEL = os.getenv(
    "RAG_RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
)
# BGE v1.5 works without a prefix, but its retrieval instructions recommend this
# prefix for short queries. Passages are embedded without it.
QUERY_PREFIX = os.getenv(
    "RAG_QUERY_PREFIX", "Represent this sentence for searching relevant passages: "
)

MAX_PAGES = int(os.getenv("RAG_MAX_PAGES", "15"))
MAX_UPLOAD_MB = int(os.getenv("RAG_MAX_UPLOAD_MB", "25"))
CHUNK_STRATEGY = "recursive"
CHUNK_WORDS = int(os.getenv("RAG_CHUNK_WORDS", "110"))
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "24"))
TOP_K = int(os.getenv("RAG_TOP_K", "5"))
CANDIDATE_K = int(os.getenv("RAG_CANDIDATE_K", "20"))
RERANK_CANDIDATES = int(os.getenv("RAG_RERANK_CANDIDATES", "6"))
RRF_K = int(os.getenv("RAG_RRF_K", "60"))
MIN_TOP_K = 3
MAX_TOP_K = 8

INGEST_TITLES = [
    ("read", "Read PDF", "Validate page limit and extract text"),
    ("chunk", "Chunk text", "Recursive sentences per page, sentence overlap"),
    ("embed", "Embed chunks", "Create dense vectors on CPU"),
    ("store", "Store in Qdrant", "Vectors + BM25 metadata payload"),
    ("index", "Build BM25 index", "Lexical index from stored payloads"),
]


def pipeline_steps() -> list[dict]:
    return [
        {"key": key, "title": title, "detail": detail, "status": "pending"}
        for key, title, detail in INGEST_TITLES
    ]
