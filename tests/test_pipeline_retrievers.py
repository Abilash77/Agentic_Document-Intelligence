from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.app.pipeline.models import EvidenceItem, PipelineResources, SubQueryRoute
from backend.app.pipeline.retrievers.graph import KuzuGraphStore, retrieve_graph_evidence
from backend.app.pipeline.retrievers.hybrid import execute_hybrid_retrieval, fuse_and_rerank_evidence
from backend.app.pipeline.retrievers.sql import execute_read_only_sql, inspect_sqlite_schema, retrieve_sql_evidence, validate_read_only_sql
from backend.app.pipeline.retrievers.vector import retrieve_vector_evidence
from backend.app.vector_store import ChromaVectorStore


def _create_sample_sqlite(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE segment_metrics (segment TEXT, fy2025_revenue_m REAL, yoy_growth REAL)")
    conn.execute("INSERT INTO segment_metrics VALUES ('Cloud Core', 12500.0, 24.5)")
    conn.execute("INSERT INTO segment_metrics VALUES ('Edge AI', 6400.0, 31.2)")
    conn.commit()
    conn.close()


def _create_sample_kuzu(db_path: Path) -> None:
    store = KuzuGraphStore(db_path)
    store.add_entities_and_relations(
        entities=[
            {"id": "e1", "name": "Cloud Core", "kind": "segment", "description": "Core cloud infrastructure", "source_file": "overview.pdf", "page": 2},
            {"id": "e2", "name": "Nova Vector Engine", "kind": "product", "description": "Distributed vector engine", "source_file": "overview.pdf", "page": 3},
        ],
        relations=[
            {"source_id": "e1", "target_id": "e2", "relation": "OPERATES", "evidence": "Cloud Core operates Nova Vector Engine.", "source_file": "overview.pdf", "page": 3}
        ],
    )


def test_vector_retriever_parent_expansion_and_fallback(tmp_path: Path):
    store = ChromaVectorStore(collection_name="test_vec_ret", storage_path=tmp_path / "chroma")
    store.upsert(
        [
            {
                "id": "rec_c1",
                "values": [0.9, 0.1, 0.0, 0.0],
                "metadata": {
                    "source_chunk_id": "c1",
                    "parent_id": "p1",
                    "source_file": "annual_report.pdf",
                    "page": 4,
                    "section_title": "Infrastructure",
                    "text": "Nova Vector Engine reduced query latency.",
                },
            }
        ],
        namespace="default",
    )
    mock_llm = MagicMock()
    mock_llm.embeddings.create.return_value = SimpleNamespace(data=[SimpleNamespace(embedding=[0.9, 0.1, 0.0, 0.0])])

    items = retrieve_vector_evidence(
        "Nova Vector Engine latency",
        vector_store=store,
        llm_client=mock_llm,
        parent_index={"p1": "Expanded parent paragraph: Nova Vector Engine reduced query latency by 40%."},
    )
    assert len(items) == 1
    assert "Expanded parent paragraph" in items[0].text
    assert items[0].source_file == "annual_report.pdf"
    assert items[0].page_number == 4

    # Fallback to child_index when embedding client fails
    broken_llm = MagicMock()
    broken_llm.embeddings.create.side_effect = RuntimeError("Embedding endpoint unreachable")
    fb_items = retrieve_vector_evidence(
        "Nova Vector Engine",
        vector_store=store,
        llm_client=broken_llm,
        parent_index={"p1": "Expanded parent paragraph: Nova Vector Engine reduced query latency by 40%."},
        child_index={"c1": {"parent_id": "p1", "text": "Nova Vector Engine reduced query latency.", "metadata": {"source_file": "annual_report.pdf", "page": 4}}},
    )
    assert len(fb_items) == 1
    assert fb_items[0].metadata["retrieval_mode"] == "lexical_fallback"
    store.delete(delete_all=True)


def test_kuzu_graph_retriever_and_missing_db(tmp_path: Path):
    kuzu_path = tmp_path / "graph_db"
    _create_sample_kuzu(kuzu_path)

    items = retrieve_graph_evidence("Which product does Cloud Core operate?", kuzu_path)
    assert len(items) >= 1
    assert "Cloud Core" in items[0].entity_names
    assert items[0].relationship_type == "OPERATES"

    assert retrieve_graph_evidence("Cloud Core", tmp_path / "nonexistent_kuzu") == []


def test_sqlite_read_only_validation_and_retrieval(tmp_path: Path):
    sql_path = tmp_path / "demo.sqlite"
    _create_sample_sqlite(sql_path)

    schema = inspect_sqlite_schema(sql_path)
    assert "segment_metrics" in schema
    assert "fy2025_revenue_m" in schema["segment_metrics"]

    with pytest.raises(ValueError):
        validate_read_only_sql("DELETE FROM segment_metrics")
    with pytest.raises(ValueError):
        validate_read_only_sql("SELECT * FROM segment_metrics; DROP TABLE segment_metrics;")
    with pytest.raises(ValueError):
        validate_read_only_sql("SELECT * FROM segment_metrics -- comment")

    res = execute_read_only_sql(sql_path, "SELECT segment, fy2025_revenue_m FROM segment_metrics ORDER BY fy2025_revenue_m DESC")
    assert res["row_count"] == 2
    assert res["rows"][0]["segment"] == "Cloud Core"

    items = retrieve_sql_evidence("What is segment revenue?", sql_path, llm_client=None)
    assert len(items) == 2
    assert items[0].source_type == "sql"
    assert items[0].sql_query is not None


def test_hybrid_reranking_and_failure_isolation(tmp_path: Path):
    # Test dedup + MMR diversity
    candidates = [
        EvidenceItem("v1", "vector", "q", "Cloud Core revenue grew 24% in FY2025.", 0.9, chunk_id="c1"),
        EvidenceItem("v1_dup", "vector", "q", "Cloud Core revenue grew 24% in FY2025.", 0.7, chunk_id="c1"),
        EvidenceItem("g1", "graph", "q", "Cloud Core --[OPERATES]--> Nova Vector Engine", 0.85, entity_names=["Cloud Core", "Nova Vector Engine"]),
    ]
    reranked = fuse_and_rerank_evidence("Cloud Core revenue and Nova Vector Engine", candidates, top_n=5)
    assert len(reranked) == 2  # duplicate chunk_id removed

    # Test execution when vector_store raises -> falls back cleanly / isolates error without crashing
    broken_store = MagicMock()
    broken_store.query.side_effect = RuntimeError("Vector backend failure")
    sql_path = tmp_path / "demo.sqlite"
    _create_sample_sqlite(sql_path)

    resources = PipelineResources(
        vector_store=broken_store,
        sql_db_path=sql_path,
        child_index={"c_fb": {"parent_id": "p_fb", "text": "Fallback Cloud Core note.", "metadata": {"source_file": "fb.txt", "page": 1}}},
        parent_index={"p_fb": "Fallback Cloud Core note."},
    )
    routes = [
        SubQueryRoute(sub_query="Cloud Core revenue", selected_sources=["vector", "sql"], primary_source="sql", reasoning="test")
    ]
    fused = execute_hybrid_retrieval("Cloud Core revenue", routes, resources)
    assert len(fused) >= 1
    assert any(item.source_type == "sql" for item in fused)
