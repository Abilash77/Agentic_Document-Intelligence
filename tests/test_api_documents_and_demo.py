from __future__ import annotations

import io
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from docx import Document as DocxDocument
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.service import AgenticDocumentService, AppResources
from backend.app.vector_store import ChromaVectorStore


def _make_docx_bytes(paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _build_test_client(tmp_path: Path) -> tuple[TestClient, AgenticDocumentService]:
    resources = AppResources(base_dir=tmp_path)
    resources.vector_store = ChromaVectorStore(
        collection_name="test_phase3_docs",
        storage_path=tmp_path / "chroma_store",
    )
    mock_llm = MagicMock()
    mock_llm.embeddings.create.side_effect = lambda model, input: SimpleNamespace(
        data=[SimpleNamespace(embedding=[0.25, 0.5, 0.25, 0.0]) for _ in input]
    )
    mock_llm.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"sub_queries": ["test"]}'))]
    )
    resources.llm_client = mock_llm
    service = AgenticDocumentService(resources=resources)
    app = create_app(service=service)
    return TestClient(app), service


def test_health_credentials_and_synthetic_demo_endpoints(tmp_path: Path):
    client, _ = _build_test_client(tmp_path)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["ok"] is True

    cred = client.get("/api/v1/credentials/validate")
    assert cred.status_code == 200
    assert "sk-proj" not in cred.text

    status = client.get("/api/v1/session-status?session_id=demo_sess")
    assert status.status_code == 200
    data = status.json()
    assert data["demo_corpus"]["corpus_id"] == "apexnova_fy2026_synthetic"
    assert data["graph_node_count"] == 7

    graph = client.get("/api/v1/graph?session_id=demo_sess")
    assert graph.status_code == 200
    assert len(graph.json()["nodes"]) == 7
    assert len(graph.json()["edges"]) == 6

    hydrate = client.post("/api/v1/demo-hydrate/jobs?session_id=demo_sess")
    assert hydrate.status_code == 200
    job_id = hydrate.json()["job_id"]
    for _ in range(30):
        st = client.get(f"/api/v1/jobs/{job_id}").json()
        if st["status"] == "completed":
            break
        time.sleep(0.05)
    assert st["status"] == "completed"

    asset = client.get("/api/v1/demo-assets/document:apexnova_fy2026_brief")
    assert asset.status_code == 200
    assert "ApexNova Cloud Systems" in asset.text

    missing_asset = client.get("/api/v1/demo-assets/document:unknown")
    assert missing_asset.status_code == 404


def test_docx_markdown_txt_upload_duplicate_and_crud(tmp_path: Path):
    client, service = _build_test_client(tmp_path)

    # 1. DOCX upload + Kuzu entity extraction
    docx_bytes = _make_docx_bytes(
        [
            "ApexNova Engineering Memo",
            "NovaVector Engine integrates with ShieldSQL across Core Cloud clusters.",
        ]
    )
    up_docx = client.post(
        "/api/v1/documents/upload?session_id=user_alpha",
        files={"file": ("memo.docx", io.BytesIO(docx_bytes), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up_docx.status_code == 200
    docx_data = up_docx.json()
    assert docx_data["success"] is True
    assert docx_data["duplicate"] is False
    assert docx_data["chunk_count"] >= 1
    assert docx_data["upserted_vectors"] >= 1
    assert docx_data["entities_extracted"] >= 1
    doc_id = docx_data["document_id"]

    # 2. Duplicate upload detection
    dup_resp = client.post(
        "/api/v1/documents/upload?session_id=user_alpha",
        files={"file": ("memo_copy.docx", io.BytesIO(docx_bytes), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["duplicate"] is True
    assert dup_resp.json()["document_id"] == doc_id

    # 3. Markdown upload
    md_bytes = b"# Release Notes\nPulseGraph v2 improves Cypher traversal throughput by 35%."
    up_md = client.post(
        "/api/v1/documents/upload?session_id=user_alpha",
        files={"file": ("release.md", io.BytesIO(md_bytes), "text/markdown")},
    )
    assert up_md.status_code == 200
    assert up_md.json()["status"] == "indexed"

    # 4. List & Get & Cross-session isolation
    listed = client.get("/api/v1/documents?session_id=user_alpha")
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    other_get = client.get(f"/api/v1/documents/{doc_id}?session_id=user_beta")
    assert other_get.status_code == 403

    # 5. Reindex & Delete
    reidx = client.post(f"/api/v1/documents/{doc_id}/reindex?session_id=user_alpha")
    assert reidx.status_code == 200
    assert reidx.json()["upserted_vectors"] >= 1

    deleted = client.delete(f"/api/v1/documents/{doc_id}?session_id=user_alpha")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404

    service.resources.vector_store.delete(delete_all=True)


def test_async_document_upload_and_validation_errors(tmp_path: Path):
    client, service = _build_test_client(tmp_path)

    # Async upload
    txt_bytes = b"Edge AI appliances deployed across European healthcare data centers in FY2026."
    resp = client.post(
        "/api/v1/documents/upload?session_id=async_sess&async_process=true",
        files={"file": ("edge_notes.txt", io.BytesIO(txt_bytes), "text/plain")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "queued"
    job_id = body["job_id"]

    job_state = {}
    for _ in range(40):
        job_state = client.get(f"/api/v1/jobs/{job_id}").json()
        if job_state["status"] == "completed":
            break
        time.sleep(0.05)
    assert job_state["status"] == "completed"
    assert job_state["progress"] == 100
    assert job_state["result"]["status"] == "indexed"

    # Validation failures
    assert client.post("/api/v1/documents/upload?session_id=s1", files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")}).status_code == 400
    assert client.post("/api/v1/documents/upload?session_id=s1", files={"file": ("bad.exe", io.BytesIO(b"bin"), "application/octet-stream")}).status_code == 400
    assert client.post("/api/v1/documents/upload?session_id=s1", files={"file": ("big.txt", io.BytesIO(b"x" * (16 * 1024 * 1024)), "text/plain")}).status_code == 400
    assert client.post("/api/v1/documents/upload?session_id=s1", files={"file": ("broken.pdf", io.BytesIO(b"%PDF-corrupt"), "application/pdf")}).status_code == 500
    assert client.delete("/api/v1/documents/..%2F..%2Fetc").status_code in (400, 404)

    service.resources.vector_store.delete(delete_all=True)
