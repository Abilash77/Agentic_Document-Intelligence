from __future__ import annotations

import logging
import re
from typing import Any, Optional

from backend.app.pipeline.models import EvidenceItem
from backend.app.provider_utils import resolve_embedding_model_name

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _lexical_score(query: str, text: str) -> float:
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(_TOKEN_RE.findall(text.lower()))
    return len(q_tokens & t_tokens) / len(q_tokens)


def _fallback_child_index_search(
    sub_query: str,
    child_index: dict[str, dict[str, Any]],
    parent_index: dict[str, str],
    top_k: int,
) -> list[EvidenceItem]:
    scored: list[tuple[float, str, dict[str, Any]]] = []
    for cid, entry in child_index.items():
        text = str(entry.get("text", ""))
        score = _lexical_score(sub_query, text)
        if score > 0:
            scored.append((score, cid, entry))
    scored.sort(key=lambda x: x[0], reverse=True)

    results: list[EvidenceItem] = []
    for idx, (score, cid, entry) in enumerate(scored[:top_k], start=1):
        meta = dict(entry.get("metadata", {}))
        parent_id = str(entry.get("parent_id") or meta.get("parent_id") or "")
        parent_text = parent_index.get(parent_id, "")
        full_text = parent_text or str(entry.get("text", ""))
        results.append(
            EvidenceItem(
                evidence_id=f"vec_fb_{cid}_{idx}",
                source_type="vector",
                sub_query=sub_query,
                text=full_text,
                score=float(score),
                title=str(meta.get("section_title") or meta.get("source_file") or "Document passage"),
                source_file=meta.get("source_file"),
                page_number=int(meta["page"]) if meta.get("page") is not None else None,
                section=meta.get("section_title"),
                chunk_id=cid,
                parent_id=parent_id or None,
                metadata={**meta, "retrieval_mode": "lexical_fallback", "child_text": entry.get("text", "")},
            )
        )
    return results


def retrieve_vector_evidence(
    sub_query: str,
    vector_store: Any,
    llm_client: Any = None,
    parent_index: Optional[dict[str, str]] = None,
    child_index: Optional[dict[str, dict[str, Any]]] = None,
    namespace: str = "default",
    top_k: int = 6,
    embedding_model: str = "text-embedding-3-small",
) -> list[EvidenceItem]:
    """
    Retrieves vector matches from ChromaDB/Pinecone, expands parent context from parent_index,
    and falls back to in-memory child_index lexical matching if embeddings or vector store fail.
    """
    parent_map = parent_index or {}
    child_map = child_index or {}

    if vector_store is None or llm_client is None:
        if child_map:
            logger.info("Vector store or embedding client unavailable; using child_index lexical fallback.")
            return _fallback_child_index_search(sub_query, child_map, parent_map, top_k=top_k)
        return []

    try:
        resolved_model = resolve_embedding_model_name(embedding_model)
        emb_resp = llm_client.embeddings.create(model=resolved_model, input=[sub_query])
        query_vector = list(emb_resp.data[0].embedding)
        query_res = vector_store.query(
            vector=query_vector,
            top_k=top_k,
            include_metadata=True,
            namespace=namespace,
        )
    except Exception as exc:
        logger.warning("Vector retrieval failed for sub-query; attempting lexical fallback: %s", exc)
        if child_map:
            return _fallback_child_index_search(sub_query, child_map, parent_map, top_k=top_k)
        return []

    items: list[EvidenceItem] = []
    for match in getattr(query_res, "matches", []) or []:
        meta = dict(getattr(match, "metadata", {}) or {})
        chunk_id = str(meta.get("source_chunk_id") or getattr(match, "id", ""))
        parent_id = str(meta.get("parent_id") or "")
        child_text = str(meta.get("child_text") or meta.get("text") or "")
        parent_text = parent_map.get(parent_id, "")
        expanded_text = parent_text or child_text
        if not expanded_text:
            continue

        page_val = meta.get("page")
        page_num = int(page_val) if isinstance(page_val, (int, float, str)) and str(page_val).isdigit() else None

        items.append(
            EvidenceItem(
                evidence_id=f"vec_{getattr(match, 'id', chunk_id)}",
                source_type="vector",
                sub_query=sub_query,
                text=expanded_text,
                score=float(getattr(match, "score", 0.0)),
                title=str(meta.get("section_title") or meta.get("source_file") or "Document passage"),
                source_file=str(meta["source_file"]) if meta.get("source_file") else None,
                page_number=page_num,
                section=str(meta["section_title"]) if meta.get("section_title") else None,
                chunk_id=chunk_id or None,
                parent_id=parent_id or None,
                metadata={**meta, "retrieval_mode": "vector_dense", "child_text": child_text},
            )
        )

    if not items and child_map:
        return _fallback_child_index_search(sub_query, child_map, parent_map, top_k=top_k)
    return items
