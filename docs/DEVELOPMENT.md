# Development Guide

Guide for developing and testing the clean-room **Agentic Document Intelligence** repository.

---

## 1. Prerequisites

- **Python 3.11+**
- **Node.js 18+ / 20+** and `npm` (for Phase 4 frontend)
- **Ollama** (recommended for local zero-cost inference):
  ```bash
  ollama pull llama3.2
  ollama pull nomic-embed-text
  ollama serve
  ```
- **Docker Desktop** (optional)

---

## 2. Environment & Dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

> **Note on Embeddings:** If switching between `nomic-embed-text` (`768`-dim) and `text-embedding-3-small` (`1536`-dim) with ChromaDB, clear `artifacts/chroma_db` or change `PINECONE_INDEX_NAME` so collection dimensions match.

---

## 3. Running Tests

Run the Phase 1 independent provider and persistence test suites:

```bash
python -m pytest tests/test_ollama_and_chroma_providers.py tests/test_chroma_persistence_restart.py -v
```

---

## 4. Clean-Room Project Structure

| Path | Phase | Purpose |
| :--- | :--- | :--- |
| `backend/app/paths.py` | Phase 1 | Repository root resolution |
| `backend/app/provider_utils.py` | Phase 1 | Ollama / Groq / OpenAI client routing |
| `backend/app/credentials.py` | Phase 1 | Env validation & connectivity preflight |
| `backend/app/vector_store.py` | Phase 1 | ChromaDB & Pinecone vector store abstraction |
| `backend/app/ingestion.py` | Phase 1 | File parsing, parent-child chunking, embedding upsert, `DocumentRegistry` |
| `backend/app/pipeline/` | Phase 2 | Clean-room guardrails, planner, router, retrievers, synthesis, evaluator |
| `backend/app/main.py`, `service.py`, `agent_graph.py` | Phase 3 | FastAPI endpoints, async job runner, LangGraph workflow |
| `frontend/` | Phase 4 | Next.js UI + staged `Dockerfile` and `nginx.conf` |
| `tests/` | Phase 1+ | Clean-room unit & integration tests |
| `docs/` | Phase 1+ | Architecture, workflow, API, and development guides |
