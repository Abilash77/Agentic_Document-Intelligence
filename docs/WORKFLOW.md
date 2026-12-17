# End-to-End Workflows

This document covers the clean-room execution flows for **Agentic Document Intelligence**, noting which stages are already implemented (Phase 1) and which are scheduled in Phases 2–4.

---

## 1. High-Level Clean-Room System Flow

```mermaid
flowchart TD
    User["User"] --> FE["Frontend Interface (Phase 4)"]
    FE --> API["Backend API (FastAPI - Phase 3)"]

    subgraph IngestionPath["Document Ingestion Path (Phase 1 Implemented)"]
        API --> DocVal["File Validation (ext, non-empty, <=15MB)"]
        DocVal --> Extract["Text Extraction (pypdf / PyMuPDF / MD / TXT)"]
        Extract --> Chunk["Parent-Child Chunking & Metadata (1200 / 350 chars)"]
        Chunk --> Embed["Embedding Generation (provider_utils.py: Ollama / OpenAI)"]
        Embed --> VDB["Vector Database (ChromaVectorStore / Pinecone) + DocumentRegistry"]
    end

    subgraph QueryPath["Agentic Query Path (Phases 2-3 Target)"]
        API --> LG["LangGraph Orchestration (StateGraph)"]
        LG --> Guard["Guardrails (Injection / Secret / PII)"]
        Guard --> Plan["Planner & Multi-Source Router"]
        Plan --> Ret["Agentic Retrieval (Vector + Parent-Child, Kuzu GraphRAG, Read-Only SQLite)"]
        Ret --> Fuse["Evidence Fusion & Synthesis (LLM)"]
        Fuse --> Verify["Verification & Bounded Repair"]
        Verify -->|"Repair / Rerun (bounded)"| LG
        Verify -->|"Accepted"| Cite["Response Generation & [Evidence N] Citations"]
    end

    VDB -.->|"Hydrated parent/child & vector indexes"| Ret
    Cite -->|"SSE / Polling Result"| FE
    FE --> User
```

---

## 2. Document Ingestion Workflow (Implemented in `backend/app/ingestion.py`)

```mermaid
sequenceDiagram
    participant Caller as API / Service Caller
    participant Ing as backend/app/ingestion.py
    participant Prov as backend/app/provider_utils.py
    participant VS as backend/app/vector_store.py
    participant Reg as DocumentRegistry

    Caller->>Ing: parse_file_content(file_bytes, filename)
    Ing-->>Caller: parsed_pages [{page_number, text, section}]
    Caller->>Ing: chunk_document_hierarchy(parsed_pages, doc_id, filename)
    Ing-->>Caller: child_records, parent_index, child_index
    Caller->>Ing: embed_and_upsert_child_records(batch_size=50)
    Ing->>Prov: embeddings.create(model, texts)
    Prov-->>Ing: embedding vectors
    Ing->>VS: upsert(vectors, namespace)
    Caller->>Reg: register_document(...)
    Reg-->>Caller: Persisted in artifacts/uploaded/<doc_id>/
```

---

## 3. Target LangGraph Query Workflow (Phases 2–3)

```mermaid
stateDiagram-v2
    [*] --> guardrails
    guardrails --> final_assembly: blocked OR conversation_meta
    guardrails --> planner: allowed query

    planner --> router: resolved_query + sub_queries
    router --> retrieval_agents: source routing + policy
    retrieval_agents --> evidence_fusion: multi-source candidates
    evidence_fusion --> answer_generator: fused facts
    answer_generator --> verification: cited markdown draft

    verification --> final_assembly: accept / budget exhausted
    verification --> repair: bounded repair
    verification --> retrieval_agents: bounded rerun

    repair --> final_assembly
    final_assembly --> [*]
```
