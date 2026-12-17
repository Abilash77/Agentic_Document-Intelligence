"""
Test ChromaDB persistence across simulated process and backend restarts.
"""
from __future__ import annotations

import gc
from pathlib import Path
from backend.app.vector_store import ChromaVectorStore


def test_chroma_persistence_across_backend_restart(tmp_path: Path):
    storage_dir = tmp_path / "chroma_test_store"
    collection_name = "test_persistence_collection"

    store1 = ChromaVectorStore(collection_name=collection_name, storage_path=storage_dir)
    test_vectors = [
        {
            "id": "doc_persisted_chunk_1",
            "values": [0.05, 0.12, 0.88, -0.42],
            "metadata": {
                "source_file": "financial_filing_2026.pdf",
                "text": "Gross margin expanded 340 basis points year-over-year.",
                "page": 14,
            },
        },
        {
            "id": "doc_persisted_chunk_2",
            "values": [-0.15, 0.72, 0.18, 0.35],
            "metadata": {
                "source_file": "financial_filing_2026.pdf",
                "text": "Capital expenditures reached $1.8B for datacenter expansion.",
                "page": 22,
            },
        },
    ]

    upserted = store1.upsert(test_vectors, namespace="test_namespace")
    assert upserted == 2
    assert store1.describe_index_stats()["total_vector_count"] == 2

    del store1
    gc.collect()

    store2 = ChromaVectorStore(collection_name=collection_name, storage_path=storage_dir)
    stats = store2.describe_index_stats()
    assert stats["total_vector_count"] == 2

    query_vector = [0.05, 0.12, 0.88, -0.42]
    res = store2.query(vector=query_vector, top_k=1, namespace="test_namespace")
    assert len(res.matches) == 1
    match = res.matches[0]
    assert match.id == "doc_persisted_chunk_1"
    assert match.score > 0.99
    assert match.metadata["source_file"] == "financial_filing_2026.pdf"
    assert "Gross margin expanded" in match.metadata["text"]

    fetched = store2.fetch(ids=["doc_persisted_chunk_1", "doc_persisted_chunk_2"])
    assert "doc_persisted_chunk_1" in fetched.vectors
    assert "doc_persisted_chunk_2" in fetched.vectors
    assert len(fetched.vectors["doc_persisted_chunk_1"].values) == 4

    store2.delete(delete_all=True)
