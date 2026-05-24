"""Document chunking for RAG ingestion pipeline."""
from __future__ import annotations

import re
import structlog
import tiktoken

logger = structlog.get_logger(__name__)

_DEFAULT_CHUNK_SIZE = 512   # tokens
_DEFAULT_CHUNK_OVERLAP = 64


def _count_tokens(text: str, model: str = "text-embedding-3-small") -> int:
    enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode(text))


def chunk_text(
    text: str,
    chunk_size: int = _DEFAULT_CHUNK_SIZE,
    overlap: int = _DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into overlapping token-aware chunks.

    Uses sentence boundaries where possible to avoid mid-sentence cuts.
    """
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())

    chunks: list[str] = []
    current_tokens = 0
    current_sentences: list[str] = []

    for sentence in sentences:
        tok_count = _count_tokens(sentence)

        if current_tokens + tok_count > chunk_size and current_sentences:
            chunks.append(" ".join(current_sentences))

            # Overlap: keep last N tokens worth of sentences
            overlap_sentences: list[str] = []
            overlap_tokens = 0
            for s in reversed(current_sentences):
                t = _count_tokens(s)
                if overlap_tokens + t > overlap:
                    break
                overlap_sentences.insert(0, s)
                overlap_tokens += t

            current_sentences = overlap_sentences
            current_tokens = overlap_tokens

        current_sentences.append(sentence)
        current_tokens += tok_count

    if current_sentences:
        chunks.append(" ".join(current_sentences))

    logger.debug("chunker.split", input_len=len(text), chunk_count=len(chunks))
    return chunks


def chunk_documents(
    documents: list[dict[str, str]],
    chunk_size: int = _DEFAULT_CHUNK_SIZE,
    overlap: int = _DEFAULT_CHUNK_OVERLAP,
) -> list[dict[str, str]]:
    """Chunk a list of {'id': str, 'text': str, 'metadata': dict} documents.

    Returns list of {'id': str, 'chunk_id': str, 'text': str, 'metadata': dict}.
    """
    result = []
    for doc in documents:
        doc_id = doc.get("id", "unknown")
        chunks = chunk_text(doc.get("text", ""), chunk_size, overlap)
        for i, chunk in enumerate(chunks):
            result.append(
                {
                    "id": doc_id,
                    "chunk_id": f"{doc_id}::chunk_{i}",
                    "text": chunk,
                    "metadata": {**doc.get("metadata", {}), "chunk_index": i},
                }
            )
    return result
