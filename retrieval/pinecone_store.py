"""Pinecone-backed vector store for multi-pod Kubernetes deployments.

Why Pinecone and not FAISS in K8s?
  FAISS stores the index on local disk. With multiple replicas each pod builds its
  own separate index and queries diverge. We hit this in staging when we scaled to
  3 pods — pod A ingested a doc, pod B couldn't find it. Pinecone is a managed
  shared index so every pod reads/writes the same data.

  Local dev: leave PINECONE_API_KEY unset → FAISS runs instead (see vector_store.py).
  Prod / staging: set PINECONE_API_KEY + PINECONE_INDEX_NAME.

Pinecone SDK: pinecone-client >= 3.0 (new pc.Index() client style, not the old
pinecone.init() global approach that was deprecated in 2024).
"""
from __future__ import annotations

import os
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

_PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "agentworkflow")
_EMBEDDING_DIM = 1536  # text-embedding-3-small


class PineconeVectorStore:
    """Thin wrapper around the Pinecone index.

    Mirrors the VectorStore interface (upsert, upsert_batch, search, count)
    so the rest of the codebase doesn't care which backend is active.
    """

    _instance: PineconeVectorStore | None = None

    def __init__(self) -> None:
        from pinecone import Pinecone  # noqa: PLC0415

        api_key = os.getenv("PINECONE_API_KEY", "")
        if not api_key:
            raise RuntimeError("PINECONE_API_KEY is not set but PineconeVectorStore was requested")

        pc = Pinecone(api_key=api_key)
        self._index = pc.Index(_PINECONE_INDEX_NAME)
        logger.info("pinecone_store.connected", index=_PINECONE_INDEX_NAME)

    @classmethod
    def instance(cls) -> "PineconeVectorStore":
        """Module-level singleton — one index client shared across the process."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ── Upsert ────────────────────────────────────────────────────────────────

    def upsert(
        self,
        chunk_id: str,
        embedding: list[float],
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        meta = {"text": text, **(metadata or {})}
        self._index.upsert(vectors=[(chunk_id, embedding, meta)])

    def upsert_batch(
        self,
        chunk_ids: list[str],
        embeddings: list[list[float]],
        texts: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        metas = metadatas or [{}] * len(chunk_ids)
        vectors = [
            (cid, emb, {"text": txt, **meta})
            for cid, emb, txt, meta in zip(chunk_ids, embeddings, texts, metas)
        ]
        # Pinecone recommends batches of 100 vectors
        batch_size = 100
        for i in range(0, len(vectors), batch_size):
            self._index.upsert(vectors=vectors[i : i + batch_size])

        logger.info("pinecone_store.upserted", count=len(chunk_ids))

    # ── Search ────────────────────────────────────────────────────────────────

    def search(
        self, query_embedding: list[float], top_k: int = 5
    ) -> list[dict[str, Any]]:
        """Query the Pinecone index; returns results in the same shape as VectorStore.search."""
        response = self._index.query(
            vector=query_embedding,
            top_k=top_k,
            include_metadata=True,
        )
        results: list[dict[str, Any]] = []
        for match in response.get("matches", []):
            meta = match.get("metadata", {})
            results.append({
                "chunk_id": match["id"],
                "score": round(float(match.get("score", 0.0)), 4),
                "text": meta.pop("text", ""),
                **meta,
            })
        return results

    def count(self) -> int:
        stats = self._index.describe_index_stats()
        return stats.get("total_vector_count", 0)
