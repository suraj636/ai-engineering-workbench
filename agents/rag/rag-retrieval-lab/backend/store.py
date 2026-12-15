"""Qdrant local vector store and a BM25 lexical index built from its payloads."""
from __future__ import annotations

from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from rank_bm25 import BM25Okapi

from .chunking import tokenize


class VectorStore:
    """Small wrapper around an embedded, persisted Qdrant collection."""

    def __init__(self, path: Path, collection: str, dim: int) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.collection = collection
        self.dim = dim
        self.client = QdrantClient(path=str(path))
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        exists = self.client.collection_exists(self.collection)
        if exists:
            info = self.client.get_collection(self.collection)
            vectors = info.config.params.vectors
            size = getattr(vectors, "size", None)
            if size != self.dim:
                self.client.delete_collection(self.collection)
                exists = False
        if not exists:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=qmodels.VectorParams(
                    size=self.dim, distance=qmodels.Distance.COSINE
                ),
            )

    def _recreate(self) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config=qmodels.VectorParams(
                size=self.dim, distance=qmodels.Distance.COSINE
            ),
        )

    def replace_all(self, points: list[qmodels.PointStruct]) -> None:
        self._recreate()
        if points:
            self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def count(self) -> int:
        return int(
            self.client.count(collection_name=self.collection, exact=True).count
        )

    def scroll_all(self) -> list[dict]:
        records: list[dict] = []
        offset = None
        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                records.append({"id": point.id, **(point.payload or {})})
            if offset is None:
                break
        records.sort(key=lambda item: int(item.get("chunk_index", 0)))
        return records

    def search_dense(self, vector: list[float], limit: int) -> list[dict]:
        response = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        return [
            {"id": point.id, **(point.payload or {}), "dense_score": float(point.score)}
            for point in response.points
        ]

    def close(self) -> None:
        self.client.close()


class BM25Index:
    """Lexical index rebuilt from the BM25 tokens stored in Qdrant payloads."""

    def __init__(self) -> None:
        self._bm25: BM25Okapi | None = None
        self._records: list[dict] = []

    def __len__(self) -> int:
        return len(self._records)

    def rebuild(self, records: list[dict]) -> None:
        self._records = []
        corpus: list[list[str]] = []
        for record in records:
            tokens = record.get("bm25_tokens")
            if not tokens:
                tokens = tokenize(record.get("text", ""))
            tokens = [str(token) for token in tokens]
            if not tokens:
                continue
            self._records.append(record)
            corpus.append(tokens)
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, limit: int) -> list[dict]:
        if self._bm25 is None or not self._records:
            return []
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scores = self._bm25.get_scores(query_tokens)
        order = sorted(
            range(len(scores)), key=lambda index: float(scores[index]), reverse=True
        )
        results: list[dict] = []
        for index in order:
            score = float(scores[index])
            if score <= 0:
                continue
            record = self._records[index]
            results.append({**record, "bm25_score": score})
            if len(results) >= limit:
                break
        return results
