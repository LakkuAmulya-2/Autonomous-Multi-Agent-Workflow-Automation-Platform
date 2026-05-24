"""Unit tests for VectorStore (no FAISS dependency)."""
import pytest
from retrieval.vector_store import VectorStore


@pytest.fixture
def store():
    return VectorStore()


class TestVectorStore:

    def test_upsert_and_count(self, store):
        store.upsert("chunk-1", [0.1, 0.2, 0.3], "Hello world", {})
        assert store.count() == 1

    def test_upsert_duplicate_updates_not_appends(self, store):
        store.upsert("chunk-1", [0.1, 0.2, 0.3], "Original", {})
        store.upsert("chunk-1", [0.4, 0.5, 0.6], "Updated", {})
        assert store.count() == 1
        assert store._metadata[0]["text"] == "Updated"

    def test_search_returns_sorted_by_score(self, store):
        store.upsert("chunk-a", [1.0, 0.0, 0.0], "Alpha", {})
        store.upsert("chunk-b", [0.0, 1.0, 0.0], "Beta", {})
        store.upsert("chunk-c", [0.0, 0.0, 1.0], "Gamma", {})
        results = store.search([1.0, 0.0, 0.0], top_k=3)
        assert results[0]["chunk_id"] == "chunk-a"
        assert results[0]["score"] > results[1]["score"]

    def test_search_empty_store_returns_empty(self, store):
        results = store.search([0.1, 0.2, 0.3])
        assert results == []

    def test_upsert_batch(self, store):
        ids = ["c1", "c2", "c3"]
        embeddings = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        texts = ["A", "B", "C"]
        store.upsert_batch(ids, embeddings, texts)
        assert store.count() == 3

    def test_search_respects_top_k(self, store):
        for i in range(10):
            store.upsert(f"chunk-{i}", [float(i), 0.0, 0.0], f"Text {i}", {})
        results = store.search([1.0, 0.0, 0.0], top_k=3)
        assert len(results) == 3
