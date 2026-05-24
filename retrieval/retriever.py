"""RAG retriever — embed query, search vector store, return context."""
from __future__ import annotations

import structlog

from retrieval.embedder import get_embedder
from retrieval.vector_store import get_vector_store

logger = structlog.get_logger(__name__)


class Retriever:
    def __init__(self, top_k: int = 5, score_threshold: float = 0.3) -> None:
        self._top_k = top_k
        self._score_threshold = score_threshold

    async def retrieve(self, query: str) -> list[dict]:
        """Retrieve relevant context chunks for a query.

        Returns list of {'chunk_id', 'text', 'score', ...metadata} dicts.
        """
        embedder = get_embedder()
        vector_store = get_vector_store()

        query_embedding = await embedder.embed_query(query)
        results = vector_store.search(query_embedding, top_k=self._top_k)

        filtered = [r for r in results if r["score"] >= self._score_threshold]
        logger.info(
            "retriever.retrieved",
            query=query[:60],
            total=len(results),
            filtered=len(filtered),
        )
        return filtered

    async def retrieve_as_context(self, query: str) -> str:
        """Return retrieved chunks formatted as a single context string."""
        chunks = await self.retrieve(query)
        if not chunks:
            return "No relevant context found in knowledge base."

        lines = []
        for i, chunk in enumerate(chunks, 1):
            score = chunk.get("score", 0)
            text = chunk.get("text", "")
            lines.append(f"[Context {i} | relevance={score:.2f}]\n{text}")

        return "\n\n".join(lines)


async def ingest_documents(
    documents: list[dict[str, str]],
) -> int:
    """Chunk, embed, and index a list of documents.

    Args:
        documents: List of {'id': str, 'text': str, 'metadata': dict}.

    Returns:
        Number of chunks indexed.
    """
    from retrieval.chunker import chunk_documents

    embedder = get_embedder()
    vector_store = get_vector_store()

    chunks = chunk_documents(documents)
    if not chunks:
        return 0

    texts = [c["text"] for c in chunks]
    embeddings = await embedder.embed_texts(texts)

    chunk_ids = [c["chunk_id"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]

    vector_store.upsert_batch(chunk_ids, embeddings, texts, metadatas)
    logger.info("retriever.ingested", doc_count=len(documents), chunk_count=len(chunks))
    return len(chunks)
