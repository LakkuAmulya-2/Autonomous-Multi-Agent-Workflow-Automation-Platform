"""FAISS-backed vector store with Pinecone fallback for multi-pod deployments.

Local mode: faiss.IndexFlatIP with L2-normalized vectors (= cosine similarity).
Persistence: faiss.write_index / faiss.read_index + JSON metadata (no pickle).
Multi-pod note: for Kubernetes, set PINECONE_API_KEY to use the shared Pinecone index.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import structlog

from configs.settings import get_settings

logger = structlog.get_logger(__name__)

_INDEX_DIR = Path("data/faiss_index")
_INDEX_FILE = _INDEX_DIR / "index.faiss"
_META_FILE = _INDEX_DIR / "metadata.json"

# text-embedding-3-small produces 1536-dimensional vectors
_EMBEDDING_DIM = 1536


class VectorStore:
    """FAISS IndexFlatIP vector store (cosine similarity via L2-normalized vectors).

    Thread-safety: single-process only. In multi-pod K8s, switch to Pinecone.
    """

    def __init__(self, dim: int = _EMBEDDING_DIM) -> None:
        self._dim = dim
        self._index = None          # faiss.IndexFlatIP — lazy-initialized
        self._metadata: list[dict[str, Any]] = []
        self._chunk_to_row: dict[str, int] = {}  # chunk_id → row in index

    # ── Index lifecycle ───────────────────────────────────────────────────────

    def _ensure_index(self) -> None:
        if self._index is None:
            import faiss  # noqa: PLC0415
            self._index = faiss.IndexFlatIP(self._dim)

    def _load_index(self) -> None:
        if _INDEX_FILE.exists() and _META_FILE.exists():
            import faiss  # noqa: PLC0415
            self._index = faiss.read_index(str(_INDEX_FILE))
            with open(_META_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            self._metadata = saved.get("metadata", [])
            self._chunk_to_row = saved.get("chunk_to_row", {})
            logger.info("vector_store.loaded", chunks=len(self._metadata))
        else:
            self._ensure_index()

    def _save_index(self) -> None:
        import faiss  # noqa: PLC0415
        _INDEX_DIR.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, str(_INDEX_FILE))
        with open(_META_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {"metadata": self._metadata, "chunk_to_row": self._chunk_to_row},
                f,
                ensure_ascii=False,
            )

    # ── Upsert ────────────────────────────────────────────────────────────────

    def upsert(
        self,
        chunk_id: str,
        embedding: list[float],
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Add or update a single chunk.

        FAISS IndexFlatIP does not support in-place vector updates.
        For an existing chunk_id only the stored metadata is updated; the
        vector remains unchanged. Full re-ingestion rebuilds the index.
        """
        self._ensure_index()
        meta = {"chunk_id": chunk_id, "text": text, **(metadata or {})}

        if chunk_id in self._chunk_to_row:
            # Update metadata in place — vector stays the same
            row = self._chunk_to_row[chunk_id]
            self._metadata[row] = meta
            return

        vec = np.array([embedding], dtype=np.float32)
        import faiss  # noqa: PLC0415
        faiss.normalize_L2(vec)          # normalise → inner product == cosine similarity

        row = self._index.ntotal
        self._index.add(vec)
        self._metadata.append(meta)
        self._chunk_to_row[chunk_id] = row

    def upsert_batch(
        self,
        chunk_ids: list[str],
        embeddings: list[list[float]],
        texts: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        metas = metadatas or [{}] * len(chunk_ids)
        for cid, emb, txt, meta in zip(chunk_ids, embeddings, texts, metas):
            self.upsert(cid, emb, txt, meta)
        self._save_index()
        logger.info("vector_store.upserted", count=len(chunk_ids))

    # ── Search ────────────────────────────────────────────────────────────────

    def search(
        self, query_embedding: list[float], top_k: int = 5
    ) -> list[dict[str, Any]]:
        """Return top_k most similar chunks by cosine similarity (0–1 range)."""
        self._ensure_index()
        if self._index.ntotal == 0:
            return []

        import faiss  # noqa: PLC0415
        q = np.array([query_embedding], dtype=np.float32)
        faiss.normalize_L2(q)

        k = min(top_k, self._index.ntotal)
        scores, indices = self._index.search(q, k)

        results: list[dict[str, Any]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._metadata):
                continue
            results.append({**self._metadata[idx], "score": round(float(score), 4)})
        return results

    def count(self) -> int:
        self._ensure_index()
        return self._index.ntotal


# ── Module-level singleton ────────────────────────────────────────────────────

_vector_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _vector_store
    settings = get_settings()

    # Prefer Pinecone in production for multi-pod compatibility
    if settings.pinecone_api_key:
        return _get_pinecone_store()

    if _vector_store is None:
        _vector_store = VectorStore()
        _vector_store._load_index()
    return _vector_store


def _get_pinecone_store() -> Any:
    """Return a thin Pinecone-backed store (used when PINECONE_API_KEY is set)."""
    from retrieval.pinecone_store import PineconeVectorStore
    return PineconeVectorStore.instance()
