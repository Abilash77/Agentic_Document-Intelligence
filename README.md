# Agentic Document Intelligence

**Agentic Document Intelligence** is an independently authored, local-first multi-source Retrieval-Augmented Generation (RAG) and agentic document question-answering platform built around **FastAPI**, **LangGraph**, **Next.js**, **ChromaDB / Pinecone**, **Kuzu GraphRAG**, and **read-only SQLite Text-to-SQL**.

It supports **100% local execution** (using **Ollama** + **ChromaDB**) as well as **cloud/hybrid execution** (using **OpenAI / Groq** + **Pinecone**), designed for live Server-Sent Events (SSE) telemetry, interactive knowledge graph exploration, custom document ingestion, and inline source citations.

> **Clean-Room Status (All Phases Complete):**
> This repository is built independently from scratch by **Abilash Aruva**. It includes the provider/vector/ingestion foundation, modular LangGraph RAG pipeline (`backend/app/pipeline/`), FastAPI REST + SSE backend (`backend/app/routes/`, `backend/app/jobs/`, `backend/app/security.py`), synthetic ApexNova demo corpus (`backend/app/demo_corpus.py`), Next.js 15 dashboard (`frontend/src/`), Docker Compose stack, and unit/API/Playwright E2E tests.

---

## Project Vision

Most RAG prototypes fail on realistic analytical questions because they rely on a single flat vector index, return small disconnected chunks, hallucinate when evidence is thin, and offer no visibility into how answers were produced. **Agentic Document Intelligence** treats document question-answering as an end-to-end systems engineering problem combining specialized retrieval, explicit quality verification, bounded corrective loops, and full pipeline observability.

---

## Problem Statement

Complex document analysis breaks standard single-index RAG pipelines across several dimensions:

1. **Multi-part questions:** A single prompt often requires decomposing into distinct sub-questions that span multiple evidence types.
2. **Heterogeneous data sources:** Quantitative metrics live in structured tables, entity relationships live in knowledge graphs, and strategic commentary lives in narrative documents.
3. **Chunk size trade-offs:** Small chunks improve vector precision but lose surrounding context; large chunks dilute embeddings.
4. **Ungrounded generation:** Without post-generation verification, LLMs fill evidence gaps with plausible but unsupported claims.
5. **Opaque execution:** Users cannot inspect which sources were queried, why a query was blocked, or how citations map to source evidence.

---

## Solution Overview

Agentic Document Intelligence addresses these issues through a modular, stateful pipeline design:

- **Security & Guardrails:** Deterministic pattern checks and LLM inspection block prompt injections and secret exfiltration while redacting PII before retrieval.
- **Query Planning & Multi-Source Routing:** Conversational follow-ups are resolved against history, decomposed into sub-queries, and routed per sub-query across vector documents, Kuzu GraphRAG, and read-only SQLite tables.
- **Parent-Child Vector Retrieval:** Child chunks (`350` chars) are indexed for retrieval precision and expanded to parent passages (`1200` chars) for complete context.
- **LangGraph State Orchestration:** A compiled `StateGraph` coordinates guardrails, planning, routing, retrieval, evidence fusion, grounded synthesis, verification, and bounded repair.
- **Live Observability:** Jobs stream component-level events over SSE to the frontend telemetry monitor while the graph view visualizes entities and relationships.

---

## Key Features

- **Dual Local & Cloud Provider Support (Implemented in Phase 1):** Route LLM and embedding calls seamlessly between local **Ollama** (`llama3.2`, `nomic-embed-text`) + **ChromaDB** and cloud **OpenAI / Groq** + **Pinecone** (`backend/app/provider_utils.py`, `backend/app/vector_store.py`).
- **Credential & Connectivity Preflight (Implemented in Phase 1):** Rejects placeholder keys and verifies Ollama, OpenAI, ChromaDB, and Pinecone readiness (`backend/app/credentials.py`).
- **Dynamic Document Ingestion (Implemented):** Validates `.pdf`, `.docx`, `.txt`, `.md`, and `.markdown` files (up to `15 MB`), detects SHA-256 duplicates, parses content (`pypdf`, `python-docx`, Markdown/Text parsers), builds parent-child hierarchies (`1200` / `350` chars), embeds in batches of `50`, upserts vectors, extracts entities/relationships into Kuzu, and persists state in `DocumentRegistry` (`backend/app/ingestion.py`).
- **LangGraph & Multi-Source Pipeline (Implemented):** Modular `backend/app/pipeline/` orchestrating guardrails, decomposition, routing, vector/GraphRAG/SQLite retrieval, verification, and `[Evidence N]` citations.
- **FastAPI Backend & SSE Streaming (Implemented):** Modular routes (`backend/app/routes/`), Pydantic schemas (`backend/app/schemas/`), async job manager with retries (`backend/app/jobs/`), rate limiting & optional API-key auth (`backend/app/security.py`), and synthetic ApexNova demo environment (`backend/app/demo_corpus.py`).
- **Containerized Deployment (Phase 1 Dockerfiles Ready):** Multi-stage Python `3.11-slim` backend and Nginx-fronted static Next.js frontend (`Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`).

---

## System Architecture

```mermaid
flowchart TB
    User["User (Browser)"] --> Frontend["Next.js Frontend (Nginx Static Export - Phase 4)"]
    Frontend -->|REST + Multipart Upload| API["FastAPI Backend (Phase 3)"]
    Frontend -->|SSE Telemetry Stream| API

    API --> Ingestion["Document Ingestion (backend/app/ingestion.py) [Phase 1]"]
    API --> LangGraph["LangGraph Orchestration (Phase 2-3)"]

    Ingestion -->|Parse & Parent-Child Chunk| Registry["DocumentRegistry (artifacts/uploaded/) [Phase 1]"]
    Ingestion -->|Batch Embeddings| VectorStore["ChromaVectorStore or Pinecone (backend/app/vector_store.py) [Phase 1]"]

    LangGraph --> Pipeline["Clean-Room Pipeline (backend/app/pipeline/) [Phase 2]"]
    Pipeline --> VectorStore
    Pipeline --> Kuzu["Kuzu GraphRAG [Phase 2]"]
    Pipeline --> SQLite["Read-Only SQLite DB [Phase 2]"]

    LLM["Ollama (Local) or OpenAI / Groq (Cloud) via backend/app/provider_utils.py [Phase 1]"] -.-> Ingestion
    LLM -.-> Pipeline
```

For architectural specifications, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Architecture Workflow

```text
Document Ingestion Flow (Implemented in backend/app/ingestion.py):
  User / Client -> Validation (ext in {.pdf,.txt,.md,.markdown}, non-empty, <=15MB)
                -> Text Extraction (pypdf / PyMuPDF fallback / Markdown & Text parsers)
                -> Parent-Child Chunking (1200/350 chars) & SHA-256 Metadata
                -> Embedding Generation (backend/app/provider_utils.py: Ollama or OpenAI)
                -> Vector Store Upsert (ChromaDB or Pinecone) + DocumentRegistry Persistence

Agentic Query Flow (Target Phases 2-3):
  User -> Frontend Interface -> FastAPI Backend -> LangGraph StateGraph
       -> Guardrails (Injection / Secret / PII) -> Planner & Multi-Source Router
       -> Retrieval Agents (Vector + Parent-Child, Kuzu GraphRAG, Read-Only SQLite)
       -> Evidence Fusion -> Grounded Answer Synthesis (LLM)
       -> Verification & Bounded Repair -> [Evidence N] Source Citations -> User
```

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for detailed Mermaid diagrams.

---

## Agentic AI Workflow

The target `LangGraph` workflow uses a compiled `StateGraph` across modular clean-room nodes in `backend/app/pipeline/` (Phase 2):

1. **`guardrails`**: Checks prompt injection, secret exfiltration, PII redaction, and conversation-meta queries.
2. **`planner` & `router`**: Resolves follow-up context, decomposes into sub-queries, and routes per sub-query to vector, graph, or SQL retrievers.
3. **`retrieval_agents`**: Executes parallel-safe retrieval against active stores.
4. **`evidence_fusion` & `answer_generator`**: Deduplicates cross-source facts and generates grounded Markdown answers with `[fact_id]` markers.
5. **`verification` & `repair`**: Evaluates faithfulness/grounding and enforces bounded retries before mapping `[Evidence N]` citations.

---

## RAG Pipeline

- **Small-to-Big Retrieval:** Child chunks (`350` chars, `50` overlap) maximize embedding match precision; matched parent IDs restore `1200`-char parent passages (`150` overlap) from `DocumentRegistry`.
- **Cross-Source Synthesis:** Combines unstructured vector chunks with structured SQL rows and knowledge-graph relationships.

---

## Document Ingestion Pipeline

Implemented in [backend/app/ingestion.py](backend/app/ingestion.py):

1. **Validation:** Rejects empty files, payloads over `15 MB`, and unsupported extensions (allowed: `.pdf`, `.txt`, `.md`, `.markdown`).
2. **Parsing:** Extracts per-page text from PDFs (`pypdf.PdfReader` with `fitz` fallback), splits Markdown on `#` headings, and groups large plain-text documents into ~2,000-character blocks.
3. **Chunking:** Produces `child_records`, `parent_index`, and `child_index` with SHA-256 content hashes and provenance metadata.
4. **Embedding & Persistence:** Embeds in batches of `50`, upserts into ChromaDB or Pinecone, and stores per-document indexes under `artifacts/uploaded/<document_id>/`.

---

## Vector Database and Retrieval

Implemented in [backend/app/vector_store.py](backend/app/vector_store.py):

- **`VECTOR_STORE=chroma` (Default):** `ChromaVectorStore` wraps `chromadb.PersistentClient` (`artifacts/chroma_db`, `hnsw:space: cosine`) with `upsert`, `query`, `fetch`, `delete`, and `describe_index_stats`.
- **`VECTOR_STORE=pinecone`:** Connects to a Pinecone index matching your embedding dimension (`768` for `nomic-embed-text`, `1024` for `mxbai-embed-large`, `1536` for `text-embedding-3-small`).

---

## Graph-Based Knowledge Retrieval & SQL

- **GraphRAG (Kuzu):** Planned in Phase 2 (`backend/app/pipeline/retrievers/graph.py`) for entity-relationship traversal.
- **Read-Only SQLite Text-to-SQL:** Planned in Phase 2 (`backend/app/pipeline/retrievers/sql.py`) using `?mode=ro` URI connections and `sqlite3.set_authorizer`.

---

## Backend Architecture

- **`backend/app/paths.py`** *(Phase 1)*: Resolves `PROJECT_ROOT` reliably from `ADI_PROJECT_ROOT` or repo markers.
- **`backend/app/provider_utils.py`** *(Phase 1)*: OpenAI-compatible wrapper routing requests to Ollama (`/v1`), Groq, or OpenAI.
- **`backend/app/credentials.py`** *(Phase 1)*: Environment validation, placeholder detection, and connectivity preflight.
- **`backend/app/vector_store.py`** *(Phase 1)*: Persistent ChromaDB and Pinecone vector store abstraction.
- **`backend/app/ingestion.py`** *(Phase 1)*: Document parsing, parent-child chunking, embedding upsert, and `DocumentRegistry`.
- **`backend/app/pipeline/`** *(Phase 2)*: Clean-room guardrails, planner, router, retrievers, synthesis, and evaluator.
- **`backend/app/main.py` & `service.py`** *(Phase 3)*: FastAPI endpoints, session/job management, and SSE streaming.

---

## Frontend Architecture

Scheduled for **Phase 4** under `frontend/` (containerized via `frontend/Dockerfile` and `frontend/nginx.conf`):

- Split-pane Next.js + React + TypeScript interface with chat & inline `[Evidence N]` citation popovers, live SSE telemetry monitor, interactive `@xyflow/react` knowledge graph explorer, and document upload vault.

---

## API Architecture

Full target REST and SSE contract (Phase 3 implementation) is specified in [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md).

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & API** | Python 3.11+, FastAPI, Uvicorn, Pydantic |
| **Orchestration** | LangGraph (`StateGraph`) |
| **LLMs & Embeddings** | Ollama (`llama3.2`, `nomic-embed-text`), OpenAI (`gpt-4o`, `gpt-4o-mini`, `text-embedding-3-small`), Groq |
| **Vector Stores** | ChromaDB (`PersistentClient`), Pinecone |
| **Graph & SQL** | Kuzu, SQLite |
| **Document Parsing** | `pypdf`, `langchain-text-splitters` |
| **Frontend (Phase 4)** | Next.js, React, TypeScript, Tailwind CSS, `@xyflow/react`, Framer Motion |
| **Containers** | Docker, Docker Compose, Nginx |

---

## Installation and Setup

### Prerequisites

- **Python 3.11+**
- **Ollama** (for local inference and embeddings):
  ```bash
  ollama pull llama3.2
  ollama pull nomic-embed-text
  ```
- **Docker & Docker Compose** (optional)

### Install Python Dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

---

## Environment Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `ollama` | `ollama`, `openai`, or `groq` |
| `EMBEDDING_PROVIDER` | `ollama` | `ollama` or `openai` |
| `VECTOR_STORE` | `chroma` | `chroma` (local) or `pinecone` (cloud) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama endpoint |
| `OLLAMA_CHAT_MODEL` | `llama3.2` | Chat model for Ollama |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Embedding model for Ollama |
| `OPENAI_API_KEY` | `your_openai_api_key_here` | Required when using `openai` provider |
| `PINECONE_API_KEY` | `your_pinecone_api_key_here` | Required when `VECTOR_STORE=pinecone` |
| `PINECONE_INDEX_NAME` | `agentic-document-intelligence` | Pinecone index / Chroma collection name |
| `ADI_USE_LANGGRAPH` | `true` | Enable LangGraph orchestration |

Never commit `.env` or API secrets.

---

## Running Locally

Phase 1 provider and vector store verification:

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
python -m pytest -v
```

*(Full FastAPI `uvicorn` + Next.js dev server startup commands activate once Phases 3–4 are completed; see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).)*

---

## Docker Deployment

Docker configuration files (`Dockerfile`, `docker-compose.yml`, `frontend/Dockerfile`, `frontend/nginx.conf`) are staged in Phase 1 and will build the complete stack once Phases 3–4 (`backend/app/main.py` and `frontend/package.json`) are completed:

```bash
cp .env.example .env
docker compose up --build
```

---

## API Documentation

See [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) for the planned endpoint schemas, SSE events, and error responses.

---

## Security

- **Input & Upload Guards (`backend/app/ingestion.py`):** Enforces file extension allowlists, `15 MB` upload limit, and path-traversal rejection in `DocumentRegistry._validate_doc_id`.
- **Credential Safety (`backend/app/credentials.py`):** Rejects placeholder credentials and never serializes raw API keys in preflight responses.
- **Secret Exclusion:** `.gitignore` ignores `.env`, `.env.*` (except `.env.example`), keys/certificates, `*.secret`, `*.secrets`, and `*credentials*.json`.

---

## Testing and Evaluation

```bash
python -m pytest
```

Phase 1 includes unit and persistence tests in `tests/test_ollama_and_chroma_providers.py` and `tests/test_chroma_persistence_restart.py`. Additional pipeline, API, security, and E2E tests will be added in Phases 2–5.

---

## Future Enhancements

- Complete Phase 2 clean-room RAG pipeline (`backend/app/pipeline/*`) including dynamic Kuzu GraphRAG ingestion for uploaded documents.
- Complete Phase 3 FastAPI runtime (`main.py`, `service.py`, `agent_graph.py`).
- Complete Phase 4 Next.js frontend (`ChatInterface`, `BrainMonitor`, `GraphVisualizer`, `DataVault`).

---

## Project Maintainer

- **Maintainer:** Abilash Aruva
- **Repository:** `Agentic-Document-Intelligence`

---

## Third-Party Libraries & Licensing

This clean-room repository is authored independently by **Abilash Aruva** using standard open-source third-party packages declared in `requirements.txt` (including FastAPI, LangGraph, ChromaDB, Kuzu, `pypdf`, `pydantic`, and `openai`) under their respective open-source licenses.
