from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.paths import PROJECT_ROOT


@dataclass
class VectorMatch:
    id: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class VectorQueryResult:
    matches: List[VectorMatch] = field(default_factory=list)


@dataclass
class VectorRecord:
    id: str
    values: List[float] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FetchResult:
    vectors: Dict[str, VectorRecord] = field(default_factory=dict)


class ChromaVectorStore:
    """
    Persistent local ChromaDB vector store exposing upsert, query, fetch, delete,
    and describe_index_stats methods.
    """

    def __init__(
        self,
        collection_name: str = "agentic-document-intelligence",
        storage_path: Optional[Path | str] = None,
    ):
        import chromadb

        self.collection_name = collection_name
        self.storage_path = Path(storage_path) if storage_path else (PROJECT_ROOT / "artifacts" / "chroma_db")
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(self.storage_path))
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(self, vectors: List[Any], namespace: str = "default") -> int:
        if not vectors:
            return 0

        ids: List[str] = []
        embeddings: List[List[float]] = []
        metadatas: List[Dict[str, Any]] = []
        documents: List[str] = []

        for v in vectors:
            if isinstance(v, (tuple, list)):
                vid = str(v[0])
                vals = v[1]
                meta = dict(v[2]) if len(v) > 2 and isinstance(v[2], dict) else {}
            elif isinstance(v, dict):
                vid = str(v.get("id", ""))
                vals = v.get("values", [])
                meta = dict(v.get("metadata", {}))
            else:
                continue

            meta["namespace"] = namespace
            sanitized_meta: Dict[str, Any] = {}
            for k, val in meta.items():
                if isinstance(val, (str, int, float, bool)):
                    sanitized_meta[k] = val
                elif isinstance(val, (list, tuple)):
                    sanitized_meta[k] = ",".join(str(item) for item in val)
                else:
                    sanitized_meta[k] = str(val)

            if isinstance(v, dict) and "text" in v and "text" not in sanitized_meta:
                sanitized_meta["text"] = str(v["text"])
            if "child_text" not in sanitized_meta and "text" in sanitized_meta:
                sanitized_meta["child_text"] = sanitized_meta["text"]

            ids.append(vid)
            embeddings.append(vals)
            metadatas.append(sanitized_meta)
            documents.append(sanitized_meta.get("text") or sanitized_meta.get("chunk_text") or sanitized_meta.get("summary") or vid)

        if not ids:
            return 0

        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,
            metadatas=metadatas,
            documents=documents,
        )
        return len(ids)

    def query(
        self,
        vector: Optional[List[float]] = None,
        top_k: int = 6,
        include_metadata: bool = True,
        namespace: str = "default",
        filter: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> VectorQueryResult:
        if vector is None:
            return VectorQueryResult(matches=[])

        where_filter = None
        if filter:
            where_filter = filter
        elif namespace:
            where_filter = {"namespace": namespace}

        total_count = self.collection.count()
        if total_count == 0:
            return VectorQueryResult(matches=[])

        n_results = min(top_k, total_count)
        try:
            results = self.collection.query(
                query_embeddings=[vector],
                n_results=n_results,
                where=where_filter,
                include=["metadatas", "distances", "documents"],
            )
        except Exception:
            results = {}

        ids_list = results.get("ids", [[]])[0] if results.get("ids") else []
        if not ids_list and where_filter:
            try:
                results = self.collection.query(
                    query_embeddings=[vector],
                    n_results=n_results,
                    include=["metadatas", "distances", "documents"],
                )
                ids_list = results.get("ids", [[]])[0] if results.get("ids") else []
            except Exception:
                pass
        distances = results.get("distances", [[]])[0] if results.get("distances") else [0.0] * len(ids_list)
        metas = results.get("metadatas", [[]])[0] if results.get("metadatas") else [{}] * len(ids_list)

        matches: List[VectorMatch] = []
        for match_id, dist, meta in zip(ids_list, distances, metas):
            score = max(0.0, min(1.0, 1.0 - (float(dist) / 2.0)))
            matches.append(VectorMatch(id=str(match_id), score=score, metadata=dict(meta or {})))

        return VectorQueryResult(matches=matches)

    def fetch(self, ids: List[str], namespace: str = "default") -> FetchResult:
        if not ids:
            return FetchResult(vectors={})
        try:
            res = self.collection.get(ids=ids, include=["embeddings", "metadatas"])
            res_ids = res.get("ids") or []
            res_embs = res.get("embeddings")
            res_metas = res.get("metadatas") or []
            vectors: Dict[str, VectorRecord] = {}
            for i, vid in enumerate(res_ids):
                vals: List[float] = []
                if res_embs is not None and len(res_embs) > i and res_embs[i] is not None:
                    vals = [float(x) for x in res_embs[i]]
                meta = res_metas[i] if i < len(res_metas) and res_metas[i] else {}
                vectors[str(vid)] = VectorRecord(
                    id=str(vid),
                    values=vals,
                    metadata=dict(meta or {}),
                )
            return FetchResult(vectors=vectors)
        except Exception:
            return FetchResult(vectors={})

    def delete(self, ids: Optional[List[str]] = None, namespace: str = "default", delete_all: bool = False) -> None:
        if delete_all:
            self.client.delete_collection(self.collection_name)
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            return

        if ids:
            try:
                self.collection.delete(ids=ids)
            except Exception as exc:
                print(f"Warning: Failed to delete IDs from ChromaDB: {exc}")

    def describe_index_stats(self) -> Dict[str, Any]:
        count = self.collection.count()
        return {
            "total_vector_count": count,
            "dimension": int(os.getenv("EMBEDDING_DIMENSION", "768")),
            "namespaces": {"default": {"vector_count": count}},
        }


def get_configured_vector_store(collection_name: Optional[str] = None) -> Any:
    """
    Returns ChromaVectorStore when VECTOR_STORE=chroma (default), otherwise Pinecone Index.
    """
    provider = os.getenv("VECTOR_STORE", "chroma").lower().strip()
    name = collection_name or os.getenv("PINECONE_INDEX_NAME", "agentic-document-intelligence").strip()

    if provider == "chroma":
        return ChromaVectorStore(collection_name=name)

    from pinecone import Pinecone
    api_key = os.getenv("PINECONE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PINECONE_API_KEY must be set when VECTOR_STORE=pinecone")
    pc = Pinecone(api_key=api_key)
    return pc.Index(name)
