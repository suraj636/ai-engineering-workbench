"""Ingestion, embeddings, Qdrant/BM25 indexing, and five retrieval modes."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

import numpy as np
from qdrant_client.http import models as qmodels
from sentence_transformers import CrossEncoder, SentenceTransformer

from . import config
from .chunking import (
    CHUNK_STRATEGY_DETAIL,
    PdfError,
    chunk_pages,
    extract_pdf_pages,
)
from .search import rrf_fuse, sigmoid
from .store import BM25Index, VectorStore


class IndexNotReadyError(RuntimeError):
    """Raised when a query arrives before a PDF has been indexed."""


class Embedder:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        if hasattr(self.model, "get_embedding_dimension"):
            self.dim = int(self.model.get_embedding_dimension())
        else:  # pragma: no cover - older sentence-transformers fallback
            self.dim = int(self.model.get_sentence_embedding_dimension())

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self.model.encode(
            texts,
            batch_size=16,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vectors, dtype=np.float32).tolist()

    def embed_query(self, text: str) -> list[float]:
        vector = self.model.encode(
            [config.QUERY_PREFIX + text],
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vector, dtype=np.float32)[0].tolist()


class Reranker:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self.model = CrossEncoder(model_name, device="cpu", max_length=512)

    def predict(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        pairs = [(query, text) for text in texts]
        raw = self.model.predict(
            pairs, batch_size=8, show_progress_bar=False, convert_to_numpy=True
        )
        return [float(value) for value in np.atleast_1d(raw)]


class RAGEngine:
    """Owns the local models, vector store, BM25 index, and active document."""

    def __init__(self) -> None:
        print("Loading embedding model ...", flush=True)
        self.embedder = Embedder(config.EMBED_MODEL)
        print(
            f"Embedding model ready: {config.EMBED_MODEL} ({self.embedder.dim}-d)",
            flush=True,
        )
        print("Loading reranker ...", flush=True)
        self.reranker = Reranker(config.RERANK_MODEL)
        print(f"Reranker ready: {config.RERANK_MODEL}", flush=True)

        self.lock = threading.RLock()
        self.store = VectorStore(
            config.QDRANT_PATH, config.COLLECTION_NAME, self.embedder.dim
        )
        self.bm25 = BM25Index()
        self.records: dict[int, dict] = {}
        self._reload_from_store()
        print(
            f"RAG engine ready: {len(self.records)} indexed chunks",
            flush=True,
        )

    # ------------------------------------------------------------------ store
    def _reload_from_store(self) -> None:
        with self.lock:
            rows = self.store.scroll_all()
            self.records = {int(row["id"]): row for row in rows}
            self.bm25.rebuild(list(self.records.values()))

    def close(self) -> None:
        self.store.close()

    def _document(self) -> dict | None:
        if not self.records:
            return None
        first = next(iter(self.records.values()))
        return {
            "filename": first.get("filename", "document.pdf"),
            "pages": int(first.get("total_pages") or 0),
            "chunks": len(self.records),
            "uploaded_at": first.get("uploaded_at"),
        }

    def status(self) -> dict:
        with self.lock:
            return {
                "indexed": bool(self.records),
                "document": self._document(),
                "chunk_count": len(self.records),
                "bm25_docs": len(self.bm25),
                "embed_model": config.EMBED_MODEL,
                "embed_dim": self.embedder.dim,
                "rerank_model": config.RERANK_MODEL,
                "vector_store": "Qdrant local (embedded)",
                "vector_metric": "cosine",
                "bm25": "rank-bm25 BM25Okapi",
                "max_pages": config.MAX_PAGES,
                "max_upload_mb": config.MAX_UPLOAD_MB,
                "chunk_strategy": config.CHUNK_STRATEGY,
                "chunk_strategy_detail": CHUNK_STRATEGY_DETAIL,
                "chunk_words": config.CHUNK_WORDS,
                "chunk_overlap": config.CHUNK_OVERLAP,
                "top_k": config.TOP_K,
                "candidate_k": config.CANDIDATE_K,
                "rerank_candidates": config.RERANK_CANDIDATES,
                "rrf_k": config.RRF_K,
                "modes": ["embedding", "embedding_rerank", "bm25", "hybrid_rrf", "hybrid_rerank"],
                "pipeline": config.pipeline_steps(),
            }

    def chunks(self, limit: int = 300) -> dict:
        """Return the stored chunk payloads for the index inspector."""
        with self.lock:
            ordered = sorted(
                self.records.values(),
                key=lambda item: int(item.get("chunk_index", 0)),
            )[: max(1, limit)]
            chunks = []
            for item in ordered:
                tokens = list(item.get("bm25_tokens") or [])
                chunks.append(
                    {
                        "id": item.get("id"),
                        "page": item.get("page"),
                        "chunk_index": item.get("chunk_index"),
                        "word_count": item.get("word_count"),
                        "char_count": item.get("char_count"),
                        "sentence_count": item.get("sentence_count"),
                        "paragraph_count": item.get("paragraph_count"),
                        "token_count": len(tokens),
                        "token_preview": tokens[:18],
                        "filename": item.get("filename"),
                        "uploaded_at": item.get("uploaded_at"),
                        "text": item.get("text", ""),
                    }
                )
            return {
                "document": self._document(),
                "total": len(self.records),
                "returned": len(chunks),
                "chunking": {
                    "chunk_words": config.CHUNK_WORDS,
                    "chunk_overlap": config.CHUNK_OVERLAP,
                    "page_aware": True,
                    "strategy": config.CHUNK_STRATEGY,
                    "strategy_detail": CHUNK_STRATEGY_DETAIL,
                    "unit": "sentence",
                    "overlap_unit": "sentence",
                    "fallback": "word window for sentences over budget",
                },
                "embedding": {
                    "model": config.EMBED_MODEL,
                    "dim": self.embedder.dim,
                    "normalized": True,
                },
                "bm25": {
                    "engine": "BM25Okapi",
                    "tokens_per_chunk": "stored in Qdrant payload as bm25_tokens",
                },
                "payload_fields": [
                    "chunk_index",
                    "page",
                    "total_pages",
                    "filename",
                    "text",
                    "word_start",
                    "word_end",
                    "word_count",
                    "char_count",
                    "sentence_count",
                    "paragraph_count",
                    "bm25_tokens",
                    "uploaded_at",
                ],
                "chunks": chunks,
            }

    # --------------------------------------------------------------- ingestion
    def ingest_pdf(self, filename: str, data: bytes, progress) -> dict:
        """Run the full ingest pipeline, calling progress(key, status, detail)."""
        with self.lock:
            progress("read", "active")
            try:
                pages, page_count = extract_pdf_pages(data, config.MAX_PAGES)
            except PdfError:
                raise
            words = sum(len(page["text"].split()) for page in pages)
            progress("read", "done", f"{page_count} pages / {words:,} words")

            progress("chunk", "active")
            chunks = chunk_pages(
                pages, config.CHUNK_WORDS, config.CHUNK_OVERLAP
            )
            if not chunks:
                raise ValueError("No text chunks could be created from this PDF.")
            progress(
                "chunk",
                "done",
                f"{len(chunks)} chunks / recursive sentences / {config.CHUNK_WORDS}w cap / {config.CHUNK_OVERLAP}w overlap",
            )

            progress("embed", "active")
            vectors = self.embedder.embed_passages([chunk["text"] for chunk in chunks])
            progress(
                "embed",
                "done",
                f"{len(vectors)} vectors / {self.embedder.dim} dims",
            )

            progress("store", "active")
            uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            points: list[qmodels.PointStruct] = []
            payloads: list[dict] = []
            for point_id, (chunk, vector) in enumerate(zip(chunks, vectors)):
                payload = {
                    "chunk_index": int(chunk["chunk_index"]),
                    "page": int(chunk["page"]),
                    "total_pages": int(page_count),
                    "filename": filename,
                    "text": chunk["text"],
                    "word_start": int(chunk["word_start"]),
                    "word_end": int(chunk["word_end"]),
                    "word_count": int(chunk["word_count"]),
                    "char_count": int(chunk["char_count"]),
                    "sentence_count": int(chunk.get("sentence_count", 0)),
                    "paragraph_count": int(chunk.get("paragraph_count", 1)),
                    "bm25_tokens": list(chunk["bm25_tokens"]),
                    "uploaded_at": uploaded_at,
                }
                points.append(
                    qmodels.PointStruct(id=point_id, vector=vector, payload=payload)
                )
                payloads.append({"id": point_id, **payload})

            self.store.replace_all(points)
            self.records = {item["id"]: item for item in payloads}
            progress("store", "done", f"{len(points)} points / vectors + metadata")

            progress("index", "active")
            self.bm25.rebuild(list(self.records.values()))
            progress("index", "done", f"{len(self.bm25)} docs in BM25")
            return self._document() or {}

    # ------------------------------------------------------------------ search
    def _rerank(
        self,
        query: str,
        candidates: list[dict],
        previous_rank_key: str,
        top_k: int,
    ) -> list[dict]:
        if not candidates:
            return []
        logits = self.reranker.predict(query, [item.get("text", "") for item in candidates])
        reranked: list[dict] = []
        for position, (candidate, logit) in enumerate(zip(candidates, logits)):
            item = dict(candidate)
            item["_rerank_logit"] = logit
            item["rerank_score"] = sigmoid(logit)
            item["_previous_rank"] = int(
                candidate.get(previous_rank_key) or (position + 1)
            )
            reranked.append(item)
        reranked.sort(key=lambda item: item["_rerank_logit"], reverse=True)
        return reranked[:top_k]

    @staticmethod
    def _public_chunk(item: dict, **fields) -> dict:
        chunk = {
            "id": item["id"],
            "filename": item.get("filename", "document.pdf"),
            "page": item.get("page"),
            "chunk_index": item.get("chunk_index"),
            "total_pages": item.get("total_pages"),
            "text": item.get("text", ""),
            "word_count": item.get("word_count"),
            "char_count": item.get("char_count"),
        }
        for key, value in fields.items():
            if isinstance(value, float):
                value = round(value, 6)
            chunk[key] = value
        return chunk

    def query(self, query: str, top_k: int | None = None) -> dict:
        query = (query or "").strip()
        if not query:
            raise ValueError("Enter a question first.")
        if len(query) > 500:
            query = query[:500]
        top_k = int(top_k or config.TOP_K)
        top_k = max(config.MIN_TOP_K, min(config.MAX_TOP_K, top_k))

        with self.lock:
            if not self.records:
                raise IndexNotReadyError(
                    "No indexed PDF yet. Upload a PDF to the vector DB first."
                )

            timings: dict[str, float] = {}
            total_start = time.perf_counter()

            start = time.perf_counter()
            query_vector = self.embedder.embed_query(query)
            timings["embed_ms"] = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            dense = self.store.search_dense(query_vector, config.CANDIDATE_K)
            for rank, item in enumerate(dense, start=1):
                item["dense_rank"] = rank
            timings["dense_ms"] = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            bm25 = self.bm25.search(query, config.CANDIDATE_K)
            for rank, item in enumerate(bm25, start=1):
                item["bm25_rank"] = rank
            timings["bm25_ms"] = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            hybrid = rrf_fuse(dense, bm25, config.RRF_K)
            timings["rrf_ms"] = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            dense_candidates = dense[: config.RERANK_CANDIDATES]
            dense_reranked = self._rerank(
                query, dense_candidates, previous_rank_key="dense_rank", top_k=top_k
            )
            timings["rerank_dense_ms"] = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            hybrid_candidates = hybrid[: config.RERANK_CANDIDATES]
            hybrid_reranked = self._rerank(
                query, hybrid_candidates, previous_rank_key="rrf_rank", top_k=top_k
            )
            timings["rerank_hybrid_ms"] = (time.perf_counter() - start) * 1000

            # Mode A: dense only.
            embedding_chunks = []
            for rank, item in enumerate(dense[:top_k], start=1):
                embedding_chunks.append(
                    self._public_chunk(
                        item,
                        rank=rank,
                        score=item["dense_score"],
                        score_label="cosine",
                        dense_rank=item.get("dense_rank"),
                        dense_score=item.get("dense_score"),
                    )
                )

            # Mode B: dense + cross-encoder rerank.
            embedding_rerank_chunks = []
            for rank, item in enumerate(dense_reranked, start=1):
                previous = item.pop("_previous_rank")
                item.pop("_rerank_logit", None)
                embedding_rerank_chunks.append(
                    self._public_chunk(
                        item,
                        rank=rank,
                        score=item["rerank_score"],
                        score_label="rerank",
                        rerank_score=item["rerank_score"],
                        dense_rank=item.get("dense_rank"),
                        dense_score=item.get("dense_score"),
                        rank_change=previous - rank,
                    )
                )

            # Mode C: BM25 only (lexical).
            bm25_chunks = []
            for rank, item in enumerate(bm25[:top_k], start=1):
                bm25_chunks.append(
                    self._public_chunk(
                        item,
                        rank=rank,
                        score=item["bm25_score"],
                        score_label="bm25",
                        bm25_rank=item.get("bm25_rank"),
                        bm25_score=item.get("bm25_score"),
                    )
                )

            # Mode D: hybrid RRF without reranking.
            hybrid_chunks = []
            for rank, item in enumerate(hybrid[:top_k], start=1):
                hybrid_chunks.append(
                    self._public_chunk(
                        item,
                        rank=rank,
                        score=item["rrf_score"],
                        score_label="rrf",
                        rrf_rank=item.get("rrf_rank"),
                        rrf_score=item.get("rrf_score"),
                        dense_rank=item.get("dense_rank"),
                        dense_score=item.get("dense_score"),
                        bm25_rank=item.get("bm25_rank"),
                        bm25_score=item.get("bm25_score"),
                    )
                )

            # Mode E: hybrid RRF + cross-encoder rerank.
            hybrid_rerank_chunks = []
            for rank, item in enumerate(hybrid_reranked, start=1):
                previous = item.pop("_previous_rank")
                item.pop("_rerank_logit", None)
                hybrid_rerank_chunks.append(
                    self._public_chunk(
                        item,
                        rank=rank,
                        score=item["rerank_score"],
                        score_label="rerank",
                        rerank_score=item["rerank_score"],
                        rrf_rank=item.get("rrf_rank"),
                        rrf_score=item.get("rrf_score"),
                        dense_rank=item.get("dense_rank"),
                        dense_score=item.get("dense_score"),
                        bm25_rank=item.get("bm25_rank"),
                        bm25_score=item.get("bm25_score"),
                        rank_change=previous - rank,
                    )
                )

            timings["total_ms"] = (time.perf_counter() - total_start) * 1000
            timings = {key: round(value, 1) for key, value in timings.items()}

            return {
                "query": query,
                "top_k": top_k,
                "candidate_k": config.CANDIDATE_K,
                "rerank_candidates": config.RERANK_CANDIDATES,
                "rrf_k": config.RRF_K,
                "chunk_count": len(self.records),
                "document": self._document(),
                "timings": timings,
                "modes": {
                    "embedding": {
                        "label": "Dense only",
                        "formula": "cosine similarity over BGE embeddings",
                        "chunks": embedding_chunks,
                    },
                    "embedding_rerank": {
                        "label": "Dense + rerank",
                        "formula": f"dense top-{config.RERANK_CANDIDATES} re-scored by cross-encoder",
                        "chunks": embedding_rerank_chunks,
                    },
                    "bm25": {
                        "label": "BM25 only",
                        "formula": "lexical BM25Okapi score over stored chunk tokens",
                        "chunks": bm25_chunks,
                    },
                    "hybrid_rrf": {
                        "label": "Hybrid RRF",
                        "formula": f"dense top-{config.CANDIDATE_K} + BM25 top-{config.CANDIDATE_K} fused with reciprocal rank fusion (k={config.RRF_K})",
                        "chunks": hybrid_chunks,
                    },
                    "hybrid_rerank": {
                        "label": "Hybrid + rerank",
                        "formula": f"RRF top-{config.RERANK_CANDIDATES} candidates re-scored by cross-encoder",
                        "chunks": hybrid_rerank_chunks,
                    },
                },
            }
