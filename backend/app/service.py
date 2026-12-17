from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from backend.app.credentials import ServiceConfigurationError, perform_full_service_preflight, validate_environment_variables
from backend.app.demo_corpus import ensure_synthetic_demo_assets
from backend.app.ingestion import (
    ALLOWED_EXTENSIONS,
    MAX_UPLOAD_SIZE_BYTES,
    DocumentRegistry,
    chunk_document_hierarchy,
    compute_sha256,
    embed_and_upsert_child_records,
    extract_document_graph_elements,
    parse_file_content,
)
from backend.app.jobs.manager import JobManager
from backend.app.paths import PROJECT_ROOT
from backend.app.pipeline.models import PipelineResources
from backend.app.pipeline.orchestrator import run_agent_pipeline
from backend.app.pipeline.retrievers.graph import KuzuGraphStore
from backend.app.provider_utils import OpenAI
from backend.app.vector_store import get_configured_vector_store

logger = logging.getLogger(__name__)

DEFAULT_SESSION_QUESTION_LIMIT = 50


@dataclass
class SessionState:
    session_id: str
    hydrated: bool = False
    question_limit: int = DEFAULT_SESSION_QUESTION_LIMIT
    questions_used: int = 0

    @property
    def questions_remaining(self) -> int:
        return max(0, self.question_limit - self.questions_used)


class AppResources:
    """Lazy-initialized backend resource container holding vector, graph, SQL, and registry stores."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = Path(base_dir) if base_dir else PROJECT_ROOT
        self.artifacts_dir = self.base_dir / "artifacts"
        self.demo_dir = self.artifacts_dir / "demo"
        self._lock = threading.Lock()
        self._initialized = False

        self.llm_client: Any = None
        self.vector_store: Any = None
        self.namespace: str = "default"
        self.parent_index: dict[str, str] = {}
        self.child_index: dict[str, dict[str, Any]] = {}
        self.document_registry = DocumentRegistry(self.artifacts_dir / "uploaded")

        self.graph_db_path: Optional[Path] = None
        self.sql_db_path: Optional[Path] = None
        self.asset_catalog: dict[str, dict[str, Any]] = {}
        self.graph_payload: dict[str, Any] = {"nodes": [], "edges": [], "graph_summary": {"node_count": 0, "edge_count": 0, "max_page": 0}}
        self.demo_corpus_metadata: Optional[dict[str, Any]] = None

    def ensure_initialized(self) -> None:
        with self._lock:
            if self._initialized:
                return

            demo = ensure_synthetic_demo_assets(self.demo_dir)
            self.graph_db_path = demo["kuzu_path"]
            self.sql_db_path = demo["sqlite_path"]
            self.asset_catalog = demo["asset_catalog"]
            self.graph_payload = demo["graph_payload"]
            self.demo_corpus_metadata = demo["demo_corpus_metadata"]

            # Index synthetic brief into parent/child fallback map so demo corpus is searchable offline too
            brief_path: Path = demo["brief_path"]
            if brief_path.exists():
                brief_pages = parse_file_content(brief_path.read_bytes(), brief_path.name)
                _, demo_parents, demo_children = chunk_document_hierarchy(brief_pages, "demo_apexnova", brief_path.name)
                self.parent_index.update(demo_parents)
                self.child_index.update(demo_children)

            # Hydrate previously uploaded documents from registry
            for doc in self.document_registry.list_documents():
                if doc.get("status") == "indexed":
                    parents, children = self.document_registry.load_document_indexes(doc["document_id"])
                    self.parent_index.update(parents)
                    self.child_index.update(children)

            if self.llm_client is None:
                try:
                    validate_environment_variables()
                    self.llm_client = OpenAI()
                except (ServiceConfigurationError, RuntimeError) as exc:
                    logger.info("LLM client unavailable at startup; pipeline will use fallback mode: %s", exc)
                    self.llm_client = None

            if self.vector_store is None:
                index_name = os.getenv("PINECONE_INDEX_NAME", "agentic-document-intelligence").strip()
                try:
                    self.vector_store = get_configured_vector_store(index_name)
                except Exception as exc:
                    logger.warning("Vector store initialization failed: %s", exc)
                    self.vector_store = None

            self._initialized = True

    def to_pipeline_resources(self) -> PipelineResources:
        return PipelineResources(
            llm_client=self.llm_client,
            vector_store=self.vector_store,
            parent_index=dict(self.parent_index),
            child_index=dict(self.child_index),
            graph_db_path=self.graph_db_path,
            sql_db_path=self.sql_db_path,
            namespace=self.namespace,
        )


class AgenticDocumentService:
    """Core application service coordinating ingestion, Phase 2 LangGraph RAG, jobs, and SSE."""

    def __init__(
        self,
        resources: Optional[AppResources] = None,
        job_manager: Optional[JobManager] = None,
    ) -> None:
        self.resources = resources or AppResources()
        self.jobs = job_manager or JobManager(max_workers=4)
        self._lock = threading.Lock()
        self.sessions: dict[str, SessionState] = {}

    def get_or_create_session(self, session_id: str) -> SessionState:
        with self._lock:
            session = self.sessions.get(session_id)
            if session is None:
                session = SessionState(session_id=session_id)
                self.sessions[session_id] = session
            return session

    def get_credentials_status(self) -> dict[str, Any]:
        return perform_full_service_preflight(strict=False)

    def get_provider_settings(self) -> dict[str, Any]:
        from backend.app.credentials import is_placeholder
        from backend.app.provider_utils import get_embedding_provider, get_llm_provider, get_ollama_base_url

        return {
            "llm_provider": get_llm_provider(),
            "embedding_provider": get_embedding_provider(),
            "vector_store": os.getenv("VECTOR_STORE", "chroma").lower().strip(),
            "ollama_base_url": get_ollama_base_url(),
            "ollama_chat_model": os.getenv("OLLAMA_CHAT_MODEL", "llama3.2").strip(),
            "ollama_embed_model": os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip(),
            "openai_pipeline_model": os.getenv("OPENAI_PIPELINE_MODEL", "gpt-4o-mini").strip(),
            "openai_answer_model": os.getenv("OPENAI_ANSWER_MODEL", "gpt-4o").strip(),
            "has_openai_key": not is_placeholder(os.getenv("OPENAI_API_KEY", "")),
            "has_groq_key": not is_placeholder(os.getenv("GROQ_API_KEY", "")),
            "has_pinecone_key": not is_placeholder(os.getenv("PINECONE_API_KEY", "")),
            "preflight": perform_full_service_preflight(strict=False),
        }

    def update_provider_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed_llm = {"ollama", "openai", "groq"}
        allowed_emb = {"ollama", "openai"}
        allowed_vs = {"chroma", "pinecone"}

        if updates.get("llm_provider"):
            val = str(updates["llm_provider"]).lower().strip()
            if val not in allowed_llm:
                raise ValueError(f"Unsupported llm_provider '{val}'.")
            os.environ["LLM_PROVIDER"] = val

        if updates.get("embedding_provider"):
            val = str(updates["embedding_provider"]).lower().strip()
            if val not in allowed_emb:
                raise ValueError(f"Unsupported embedding_provider '{val}'.")
            os.environ["EMBEDDING_PROVIDER"] = val

        if updates.get("vector_store"):
            val = str(updates["vector_store"]).lower().strip()
            if val not in allowed_vs:
                raise ValueError(f"Unsupported vector_store '{val}'.")
            os.environ["VECTOR_STORE"] = val

        env_map = {
            "ollama_base_url": "OLLAMA_BASE_URL",
            "ollama_chat_model": "OLLAMA_CHAT_MODEL",
            "ollama_embed_model": "OLLAMA_EMBED_MODEL",
            "openai_pipeline_model": "OPENAI_PIPELINE_MODEL",
            "openai_answer_model": "OPENAI_ANSWER_MODEL",
        }
        for key, env_name in env_map.items():
            if updates.get(key):
                os.environ[env_name] = str(updates[key]).strip()

        # Reset client/store so next call uses updated provider configuration
        with self._lock:
            self.resources.llm_client = None
            self.resources.vector_store = None
            self.resources._initialized = False

        return self.get_provider_settings()

    def get_session_status(self, session_id: str) -> dict[str, Any]:
        self.resources.ensure_initialized()
        session = self.get_or_create_session(session_id)
        uploaded = self.resources.document_registry.list_documents(session_id=session_id)
        filenames = [d["filename"] for d in uploaded if d.get("status") == "indexed"]
        if self.resources.demo_corpus_metadata:
            doc_title = self.resources.demo_corpus_metadata["document"]["title"]
            if doc_title not in filenames:
                filenames.insert(0, doc_title)

        return {
            "session_id": session_id,
            "has_any_data": True,
            "uploaded_files": filenames,
            "uploaded_documents": uploaded,
            "questions_remaining": session.questions_remaining,
            "graph_node_count": self.resources.graph_payload.get("graph_summary", {}).get("node_count", 0),
            "demo_corpus": self.resources.demo_corpus_metadata,
        }

    def _validate_upload_payload(self, filename: str, content: bytes) -> tuple[str, str]:
        if not content:
            raise ValueError("Uploaded file is empty.")
        if len(content) > MAX_UPLOAD_SIZE_BYTES:
            raise ValueError(f"File size exceeds maximum limit of {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB.")
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError(f"File type '{ext}' is not supported. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
        content_hash = compute_sha256(content)
        clean_stem = re.sub(r"[^a-zA-Z0-9_\-.]", "_", Path(filename).stem)[:48] or "document"
        doc_id = f"doc_{clean_stem}_{content_hash[:12]}"
        return doc_id, content_hash

    def _process_document_bytes(
        self,
        doc_id: str,
        content_hash: str,
        filename: str,
        content: bytes,
        session_id: str,
        emit: Optional[Callable[[str, str, Optional[int]], None]] = None,
    ) -> dict[str, Any]:
        self.resources.ensure_initialized()
        if emit:
            emit("Ingestion", f"Extracting text from '{filename}'...", 20)

        self.resources.document_registry.set_document_status(
            document_id=doc_id,
            filename=filename,
            file_size=len(content),
            status="processing",
            session_id=session_id,
            content_hash=content_hash,
        )

        try:
            parsed_pages = parse_file_content(content, filename)
            if emit:
                emit("Chunking", f"Parsed {len(parsed_pages)} page(s)/section(s); building parent-child chunks...", 40)

            child_records, parent_index, child_index = chunk_document_hierarchy(parsed_pages, doc_id, filename)
            record_ids = [r["record_id"] for r in child_records]

            upserted_count = 0
            if self.resources.llm_client is not None and self.resources.vector_store is not None and child_records:
                if emit:
                    emit("Embeddings", f"Embedding and indexing {len(child_records)} chunk(s)...", 65)
                try:
                    upserted_count = embed_and_upsert_child_records(
                        child_records,
                        openai_client=self.resources.llm_client,
                        vector_index=self.resources.vector_store,
                        namespace=self.resources.namespace,
                    )
                except Exception as exc:
                    logger.warning("Vector embedding upsert failed; retaining in-memory lexical index: %s", exc)

            # Extract entities/relationships into Kuzu GraphRAG store
            entities, relations = extract_document_graph_elements(parsed_pages, doc_id, filename)
            if self.resources.graph_db_path and entities:
                if emit:
                    emit("GraphRAG", f"Storing {len(entities)} extracted entity node(s) in Kuzu...", 85)
                try:
                    KuzuGraphStore(self.resources.graph_db_path).add_entities_and_relations(entities, relations)
                except Exception as exc:
                    logger.warning("Kuzu entity extraction persistence failed: %s", exc)

            with self._lock:
                self.resources.parent_index.update(parent_index)
                self.resources.child_index.update(child_index)

            info = self.resources.document_registry.register_document(
                document_id=doc_id,
                filename=filename,
                file_size=len(content),
                page_count=len(parsed_pages),
                chunk_count=len(child_records),
                record_ids=record_ids,
                parent_index=parent_index,
                child_index=child_index,
                session_id=session_id,
                content_hash=content_hash,
                entity_count=len(entities),
                status="indexed",
            )
            return {
                "success": True,
                "duplicate": False,
                "document_id": doc_id,
                "filename": filename,
                "page_count": len(parsed_pages),
                "chunk_count": len(child_records),
                "upserted_vectors": upserted_count,
                "entities_extracted": len(entities),
                "status": "indexed",
                "created_at": info["created_at"],
            }
        except Exception as exc:
            self.resources.document_registry.set_document_status(
                document_id=doc_id,
                filename=filename,
                file_size=len(content),
                status="failed",
                session_id=session_id,
                content_hash=content_hash,
                error=str(exc),
            )
            raise

    def upload_document(
        self,
        filename: str,
        content: bytes,
        session_id: str,
        async_process: bool = False,
    ) -> dict[str, Any]:
        doc_id, content_hash = self._validate_upload_payload(filename, content)
        self.resources.ensure_initialized()

        existing = self.resources.document_registry.find_by_content_hash(content_hash, session_id=session_id)
        if existing is not None:
            return {
                "success": True,
                "duplicate": True,
                "document_id": existing["document_id"],
                "filename": existing["filename"],
                "page_count": existing.get("page_count", 0),
                "chunk_count": existing.get("chunk_count", 0),
                "upserted_vectors": 0,
                "entities_extracted": existing.get("entity_count", 0),
                "status": existing.get("status", "indexed"),
                "created_at": existing["created_at"],
            }

        if async_process:
            self.resources.document_registry.set_document_status(
                document_id=doc_id,
                filename=filename,
                file_size=len(content),
                status="queued",
                session_id=session_id,
                content_hash=content_hash,
            )

            def _bg_runner(job_id: str) -> dict[str, Any]:
                return self._process_document_bytes(
                    doc_id,
                    content_hash,
                    filename,
                    content,
                    session_id,
                    emit=lambda comp, msg, prog: self.jobs.add_event(job_id, comp, msg, progress=prog),
                )

            job = self.jobs.submit("doc_ingest", session_id, _bg_runner, max_retries=1)
            return {
                "success": True,
                "duplicate": False,
                "document_id": doc_id,
                "filename": filename,
                "status": "queued",
                "job_id": job.job_id,
                "created_at": self.resources.document_registry.get_document(doc_id)["created_at"],
            }

        return self._process_document_bytes(doc_id, content_hash, filename, content, session_id)

    def list_documents(self, session_id: Optional[str] = None) -> list[dict[str, Any]]:
        return self.resources.document_registry.list_documents(session_id=session_id)

    def get_document(self, document_id: str, session_id: Optional[str] = None) -> dict[str, Any]:
        doc = self.resources.document_registry.get_document(document_id)
        if not doc:
            raise KeyError(f"Document '{document_id}' not found.")
        owner = doc.get("session_id")
        if session_id and owner and owner != session_id:
            raise PermissionError(f"Access denied: Document '{document_id}' belongs to another session.")
        return doc

    def delete_document(self, document_id: str, session_id: Optional[str] = None) -> dict[str, Any]:
        doc = self.get_document(document_id, session_id=session_id)
        self.resources.ensure_initialized()

        record_ids = doc.get("record_ids", [])
        if record_ids and self.resources.vector_store is not None and hasattr(self.resources.vector_store, "delete"):
            try:
                self.resources.vector_store.delete(ids=record_ids, namespace=self.resources.namespace)
            except Exception as exc:
                logger.warning("Failed deleting vectors for '%s': %s", document_id, exc)

        parents, children = self.resources.document_registry.load_document_indexes(document_id)
        with self._lock:
            for cid in children:
                self.resources.child_index.pop(cid, None)
            for pid in parents:
                self.resources.parent_index.pop(pid, None)

        self.resources.document_registry.remove_document(document_id)
        return {"success": True, "deleted_document_id": document_id}

    def reindex_document(self, document_id: str, session_id: Optional[str] = None) -> dict[str, Any]:
        doc = self.get_document(document_id, session_id=session_id)
        self.resources.ensure_initialized()
        parents, children = self.resources.document_registry.load_document_indexes(document_id)
        with self._lock:
            self.resources.parent_index.update(parents)
            self.resources.child_index.update(children)

        upserted = 0
        if self.resources.llm_client is not None and self.resources.vector_store is not None and children:
            records = [
                {
                    "record_id": f"rec_{cid}",
                    "source_chunk_id": cid,
                    "parent_id": entry.get("parent_id", ""),
                    "document_id": document_id,
                    "text": entry.get("text", ""),
                    "metadata": entry.get("metadata", {}),
                }
                for cid, entry in children.items()
            ]
            try:
                upserted = embed_and_upsert_child_records(
                    records,
                    openai_client=self.resources.llm_client,
                    vector_index=self.resources.vector_store,
                    namespace=self.resources.namespace,
                )
            except Exception as exc:
                logger.warning("Reindex vector upsert skipped: %s", exc)

        return {
            "success": True,
            "reindexed_document_id": document_id,
            "chunk_count": doc.get("chunk_count", len(children)),
            "upserted_vectors": upserted,
            "status": doc.get("status", "indexed"),
        }

    def get_graph_payload(self, session_id: str) -> dict[str, Any]:
        self.resources.ensure_initialized()
        session = self.get_or_create_session(session_id)
        session.hydrated = True
        return self.resources.graph_payload

    def get_demo_asset(self, asset_id: str) -> dict[str, Any]:
        self.resources.ensure_initialized()
        asset = self.resources.asset_catalog.get(asset_id)
        if asset is None:
            raise KeyError(asset_id)
        return asset

    def _map_pipeline_event(self, job_id: str, component: str, message: str) -> None:
        # Emit safe operational milestones without exposing private chain-of-thought
        progress_map = {
            "Guardrails": 15,
            "Conversation Memory": 20,
            "Planner": 30,
            "Router": 40,
            "Retriever": 60,
            "Synthesizer": 75,
            "Verification": 85,
            "Repair": 90,
            "Final Assembly": 95,
        }
        prog = progress_map.get(component)
        if component == "Router":
            self.jobs.add_event(job_id, "Retrieval", "Retrieval started.", progress=prog)
        elif component == "Retriever":
            self.jobs.add_event(job_id, "Retrieval", f"Sources retrieved: {message}", progress=prog)
        elif component == "Synthesizer":
            self.jobs.add_event(job_id, "Synthesis", "Answer generated.", progress=prog)
        elif component == "Verification":
            self.jobs.add_event(job_id, "Verification", f"Verification completed ({message}).", progress=prog)
        else:
            self.jobs.add_event(job_id, component, message, progress=prog)

    def run_sync_query(
        self,
        session_id: str,
        query: str,
        conversation_history: Optional[list[dict[str, Any]]] = None,
        emit_event: Optional[Callable[[str, str], None]] = None,
    ) -> dict[str, Any]:
        self.resources.ensure_initialized()
        session = self.get_or_create_session(session_id)
        if session.questions_remaining <= 0:
            raise ValueError("Question limit reached for this session.")

        result = run_agent_pipeline(
            query=query,
            resources=self.resources.to_pipeline_resources(),
            conversation_history=conversation_history or [],
            emit_event=emit_event,
        )
        if result.get("status") != "blocked":
            session.questions_used += 1
        return result

    def create_chat_job(
        self,
        session_id: str,
        query: str,
        conversation_history: Optional[list[dict[str, Any]]] = None,
    ) -> str:
        def _runner(job_id: str) -> dict[str, Any]:
            return self.run_sync_query(
                session_id=session_id,
                query=query,
                conversation_history=conversation_history,
                emit_event=lambda comp, msg: self._map_pipeline_event(job_id, comp, msg),
            )

        record = self.jobs.submit("chat", session_id, _runner, max_retries=1)
        return record.job_id

    def create_demo_hydrate_job(self, session_id: str) -> str:
        def _runner(job_id: str) -> dict[str, Any]:
            self.jobs.add_event(job_id, "DemoHydrate", "Initializing synthetic ApexNova demo corpus...", progress=25)
            self.resources.ensure_initialized()
            session = self.get_or_create_session(session_id)
            session.hydrated = True
            self.jobs.add_event(job_id, "GraphRAG", "Synthetic Kuzu graph ready.", progress=60)
            self.jobs.add_event(job_id, "SQL", "Synthetic read-only SQLite dataset ready.", progress=85)
            return self.get_session_status(session_id)

        record = self.jobs.submit("demo_hydrate", session_id, _runner, max_retries=0)
        return record.job_id

    def get_job_status(self, job_id: str, after: int = 0) -> dict[str, Any]:
        return self.jobs.get_status(job_id, after=after)
