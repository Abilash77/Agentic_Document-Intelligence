# System Architecture

This document defines the clean-room architecture of **Agentic Document Intelligence**, distinguishing **Phase 1 implemented modules** from **Phases 2–4 target modules**.

---

## 1. High-Level Component Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (Phase 4 Target - Next.js / React)"]
        UI_Chat["ChatInterface"]
        UI_Brain["BrainMonitor (SSE Telemetry)"]
        UI_Graph["GraphVisualizer (@xyflow/react)"]
        UI_Vault["DataVault (Upload & Corpus)"]
    end

    subgraph Backend["FastAPI Backend (Phase 3 Target)"]
        REST["REST Endpoints (/api/v1/*)"]
        SSE["SSE Stream (/api/v1/jobs/{job_id}/stream)"]
        Service["Application Service & Job Executor"]
    end

    subgraph Orchestration["LangGraph & Pipeline (Phase 2 Target)"]
        Graph["Compiled StateGraph (backend/app/agent_graph.py)"]
        Pipe["Clean-Room Pipeline (backend/app/pipeline/*)"]
    end

    subgraph Foundation["Core Foundation & Ingestion (Phase 1 Implemented)"]
        Paths["backend/app/paths.py"]
        Creds["backend/app/credentials.py"]
        Ingestion["backend/app/ingestion.py"]
        Vector["backend/app/vector_store.py"]
        Providers["backend/app/provider_utils.py"]
    end

    subgraph Storage["Data & Retrieval Stores"]
        Chroma["ChromaDB (artifacts/chroma_db) / Pinecone"]
        Registry["DocumentRegistry (artifacts/uploaded/)"]
        Kuzu["Kuzu GraphRAG DB (Phase 2)"]
        SQLite["SQLite Read-Only DB (Phase 2)"]
    end

    UI_Chat -->|POST chat job / SSE| REST
    UI_Chat --> SSE
    UI_Chat --> UI_Brain
    UI_Graph -->|GET /api/v1/graph| REST
    UI_Vault -->|Upload / List / Delete| REST

    REST --> Service
    SSE --> Service
    Service --> Creds
    Service --> Ingestion
    Service --> Graph
    Graph --> Pipe

    Ingestion --> Paths
    Ingestion --> Providers
    Ingestion --> Vector
    Ingestion --> Registry
    Vector --> Chroma

    Pipe --> Vector
    Pipe --> Providers
    Pipe --> Kuzu
    Pipe --> SQLite
```

---

## 2. Phase 1 Implemented Components

### Path & Root Resolution (`backend/app/paths.py`)
Resolves `PROJECT_ROOT` via `ADI_PROJECT_ROOT` or by scanning upward for `backend/` and `requirements.txt`.

### Provider Abstraction (`backend/app/provider_utils.py`)
Exposes an `OpenAI` client subclass (`RealOpenAI`) that routes chat completions and embeddings transparently:
- **`ollama`:** Routes to `${OLLAMA_BASE_URL}/v1` (`http://localhost:11434/v1` by default) using `OLLAMA_CHAT_MODEL` (`llama3.2`) and `OLLAMA_EMBED_MODEL` (`nomic-embed-text`).
- **`groq`:** Routes to `https://api.groq.com/openai/v1` using `GROQ_API_KEY`.
- **`openai`:** Routes to OpenAI Cloud using `OPENAI_API_KEY` (`OPENAI_PIPELINE_MODEL` / `OPENAI_ANSWER_MODEL`).

### Credential Preflight (`backend/app/credentials.py`)
- Rejects missing or placeholder secrets (`your_openai_api_key_here`, `mock-key`, etc.).
- Verifies connectivity and index vector dimensions for Ollama, OpenAI, ChromaDB, and Pinecone (`perform_full_service_preflight`).

### Vector Store Abstraction (`backend/app/vector_store.py`)
- **`ChromaVectorStore`:** Persistent local store (`chromadb.PersistentClient` at `artifacts/chroma_db`, cosine distance) supporting `upsert`, `query`, `fetch`, `delete`, and `describe_index_stats`.
- **`get_configured_vector_store()`:** Returns `ChromaVectorStore` when `VECTOR_STORE=chroma` or a Pinecone `Index` when `VECTOR_STORE=pinecone`.

### Document Ingestion & Registry (`backend/app/ingestion.py`)
- Validates extensions (`.pdf`, `.txt`, `.md`, `.markdown`) and max size (`15 MB`).
- Parses PDF (`pypdf.PdfReader` + optional `fitz` fallback), Markdown (`#` headings), and plain text.
- Creates parent (`1200` chars, `150` overlap) and child (`350` chars, `50` overlap) chunks with SHA-256 hashes.
- Embeds in batches of `50`, upserts vectors, and persists `registry.json`, `parent_index.json`, `child_index.json`, and `record_ids.json` under `artifacts/uploaded/<document_id>/`.

---

## 3. Target Components (Phases 2–4)

- **Phase 2 (`backend/app/pipeline/`):** Clean-room `guardrails.py`, `planner.py`, `router.py`, `retrievers/{vector,graph,sql}.py`, `synthesis.py`, and `evaluator.py`.
- **Phase 3 (`backend/app/main.py`, `service.py`, `agent_graph.py`):** FastAPI REST + SSE server, session/job management, and compiled LangGraph orchestration wiring `backend/app/pipeline/*`.
- **Phase 4 (`frontend/`):** Next.js static UI (`frontend/Dockerfile`, `frontend/nginx.conf` already staged).
