# API Documentation

Implemented FastAPI contract for **Agentic Document Intelligence** (`backend/app/main.py` and `backend/app/routes/`).

Base URL (local development): `http://127.0.0.1:8000` (or `http://localhost:3000/api/...` behind Nginx).

- **Authentication:** Optional `X-API-Key` or `Authorization: Bearer <key>` checked when `ADI_API_KEY` is configured.
- **Rate Limiting:** Sliding-window per-client throttling controlled by `ADI_RATE_LIMIT_PER_MINUTE` (default `120` requests/minute, returning HTTP `429` when exceeded).

---

## 1. Health & Preflight

### `GET /health`
Returns service liveness (`{"ok": true, "service": "Agentic Document Intelligence", "version": "0.2.0"}`).

### `GET /api/v1/credentials/validate`
Runs `perform_full_service_preflight(strict=False)` from `backend/app/credentials.py` without exposing raw API keys.

---

## 2. Session & Synthetic Demo Corpus

### `GET /api/v1/session-status?session_id=...`
Returns session question quota, indexed documents, graph node count, and synthetic ApexNova demo metadata.

### `POST /api/v1/demo-hydrate/jobs?session_id=...`
Queues an asynchronous initialization job returning `{"success": true, "job_id": "...", "status": "running"}`.

### `GET /api/v1/graph?session_id=...`
Returns `{nodes, edges, graph_summary}` for interactive visualization.

### `GET /api/v1/demo-assets/{asset_id}`
Downloads synthetic demo files (`document:apexnova_fy2026_brief` or `dataset:apexnova_segment_metrics`). Returns `404` for unknown asset IDs.

---

## 3. Agent Chat & Query Endpoints

### `POST /api/v1/chat`
Synchronous conversational turn executing the LangGraph RAG pipeline.
- **Query Param:** `session_id` (default `"default"`)
- **Request Body:** `{"query": "...", "conversation_history": [...]}`
- **Response (`200 OK`):** `AgentResponse` (`status`, `answer`, `citations`, `evaluation`, `sources_used`, `original_query`, `resolved_query`, `guardrails`, `events`, `runtime_history`).

### `POST /api/v1/query`
Synchronous single-call query endpoint accepting `{"query": "...", "session_id": "...", "conversation_history": [...]}` and returning `AgentResponse`.

### `POST /api/v1/chat/jobs?session_id=...`
Queues an asynchronous LangGraph query job returning `{"success": true, "job_id": "...", "status": "running"}`.

### `POST /api/v1/chat/stream?session_id=...`
Direct Server-Sent Events (`text/event-stream`) endpoint emitting `event: telemetry`, `event: complete`, or `event: error`.

---

## 4. Job Status & SSE Streaming

### `GET /api/v1/jobs/{job_id}?after=0`
Returns job status (`queued`, `running`, `retrying`, `completed`, `failed`), `progress` (`0..100`), `attempts`, incremental `events` from index `after`, `next_after`, `result`, and `error`. Returns `404` if `job_id` is unknown.

### `GET /api/v1/jobs/{job_id}/stream`
Server-Sent Events (`text/event-stream`) endpoint streaming:
- `event: telemetry` (`{timestamp, component, data, progress}`)
- `event: complete` (final result JSON)
- `event: error` (`{"error": "..."}`)

---

## 5. Document Ingestion & Management

### `POST /api/v1/documents/upload?session_id=...&async_process=false`
Uploads `.pdf`, `.docx`, `.txt`, `.md`, or `.markdown` files (`<= 15 MB`):
- Detects duplicate uploads via SHA-256 `content_hash` (`duplicate: true`).
- Extracts text, creates parent-child chunks (`1200` / `350` chars), upserts embeddings to ChromaDB/Pinecone, extracts entities/relations into Kuzu, and persists metadata in `DocumentRegistry`.
- When `async_process=true`, queues a background `doc_ingest` job and returns `status: "queued"` with `job_id`.

### `GET /api/v1/documents?session_id=...`
Lists registered documents and processing status (`queued`, `processing`, `indexed`, `failed`).

### `GET /api/v1/documents/{document_id}?session_id=...`
Returns metadata for one document (`404` if missing, `403` on cross-session access).

### `DELETE /api/v1/documents/{document_id}?session_id=...`
Deletes vectors, removes in-memory parent/child entries, and deletes stored registry metadata.

### `POST /api/v1/documents/{document_id}/reindex?session_id=...`
Reloads parent/child indexes and re-upserts vectors for an existing registered document.
