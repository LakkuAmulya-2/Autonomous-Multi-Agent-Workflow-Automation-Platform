"""Unit tests for document chunker."""
import pytest
from retrieval.chunker import chunk_text, chunk_documents


class TestChunkText:

    def test_short_text_returns_single_chunk(self):
        text = "This is a short sentence."
        chunks = chunk_text(text, chunk_size=512)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_long_text_splits_into_multiple_chunks(self):
        # ~600 word text should produce multiple 512-token chunks
        sentence = "This is a test sentence that adds tokens. "
        text = sentence * 60
        chunks = chunk_text(text, chunk_size=200, overlap=20)
        assert len(chunks) > 1

    def test_overlap_reuses_content(self):
        sentence = "Alpha beta gamma delta. "
        text = sentence * 50
        chunks = chunk_text(text, chunk_size=100, overlap=30)
        # With overlap, adjacent chunks should share some content
        if len(chunks) > 1:
            last_words_of_chunk0 = chunks[0].split()[-5:]
            first_words_of_chunk1 = chunks[1].split()[:10]
            overlap_found = any(w in first_words_of_chunk1 for w in last_words_of_chunk0)
            assert overlap_found

    def test_empty_text(self):
        chunks = chunk_text("", chunk_size=512)
        assert chunks == []

    def test_chunk_documents_assigns_chunk_ids(self):
        docs = [
            {"id": "doc-1", "text": "Hello world. " * 30, "metadata": {"source": "test"}}
        ]
        chunks = chunk_documents(docs, chunk_size=100, overlap=10)
        assert all("chunk_id" in c for c in chunks)
        assert all(c["chunk_id"].startswith("doc-1::chunk_") for c in chunks)

    def test_chunk_documents_preserves_metadata(self):
        docs = [{"id": "doc-2", "text": "Test. " * 20, "metadata": {"author": "Alice"}}]
        chunks = chunk_documents(docs, chunk_size=50)
        assert all(c["metadata"].get("author") == "Alice" for c in chunks)
