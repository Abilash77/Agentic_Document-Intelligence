from __future__ import annotations

import concurrent.futures
import logging
import re
from typing import Any

from backend.app.pipeline.models import EvidenceItem, PipelineResources, SubQueryRoute
from backend.app.pipeline.retrievers.graph import retrieve_graph_evidence
from backend.app.pipeline.retrievers.sql import retrieve_sql_evidence
from backend.app.pipeline.retrievers.vector import retrieve_vector_evidence

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    union = tokens_a | tokens_b
    return len(tokens_a & tokens_b) / len(union) if union else 0.0


def fuse_and_rerank_evidence(
    query: str,
    candidates: list[EvidenceItem],
    alpha: float = 0.65,
    mmr_lambda: float = 0.75,
    top_n: int = 8,
) -> list[EvidenceItem]:
    """
    Deduplicates cross-source candidates, scores with hybrid dense+lexical fusion,
    and applies Maximal Marginal Relevance (MMR) for diverse top-N selection.
    """
    if not candidates:
        return []

    query_tokens = tokenize(query)

    # Deduplicate by normalized chunk/content key, keeping the highest base score
    deduped: dict[str, EvidenceItem] = {}
    for item in candidates:
        normalized_text = " ".join(item.text.split()).lower()[:160]
        dedup_key = (
            f"chunk:{item.chunk_id}"
            if item.chunk_id
            else f"{item.source_type}:{normalized_text}"
        )
        existing = deduped.get(dedup_key)
        if existing is None or item.score > existing.score:
            deduped[dedup_key] = item

    scored_pool: list[tuple[float, EvidenceItem, set[str]]] = []
    for item in deduped.values():
        doc_tokens = tokenize(item.text)
        lexical = (len(query_tokens & doc_tokens) / len(query_tokens)) if query_tokens else 0.0
        dense = max(0.0, min(1.0, float(item.score)))
        hybrid_score = (alpha * dense) + ((1.0 - alpha) * lexical)
        item.score = round(hybrid_score, 4)
        scored_pool.append((hybrid_score, item, doc_tokens))

    scored_pool.sort(key=lambda pair: pair[0], reverse=True)

    # MMR diversification
    selected: list[tuple[EvidenceItem, set[str]]] = []
    remaining = list(scored_pool)

    while remaining and len(selected) < top_n:
        if not selected:
            _, best_item, best_tokens = remaining.pop(0)
            selected.append((best_item, best_tokens))
            continue

        best_idx = 0
        best_mmr = float("-inf")
        for idx, (rel_score, _item, doc_tokens) in enumerate(remaining):
            redundancy = max(_jaccard_similarity(doc_tokens, sel_tokens) for _, sel_tokens in selected)
            mmr_score = (mmr_lambda * rel_score) - ((1.0 - mmr_lambda) * redundancy)
            if mmr_score > best_mmr:
                best_mmr = mmr_score
                best_idx = idx

        _, chosen_item, chosen_tokens = remaining.pop(best_idx)
        selected.append((chosen_item, chosen_tokens))

    return [item for item, _ in selected]


def _run_source_for_route(
    route: SubQueryRoute,
    source: str,
    resources: PipelineResources,
    top_k: int,
    model: str,
) -> list[EvidenceItem]:
    if source == "vector":
        return retrieve_vector_evidence(
            route.sub_query,
            vector_store=resources.vector_store,
            llm_client=resources.llm_client,
            parent_index=resources.parent_index,
            child_index=resources.child_index,
            namespace=resources.namespace,
            top_k=top_k,
        )
    if source == "graph":
        return retrieve_graph_evidence(
            route.sub_query,
            graph_db_path=resources.graph_db_path,
            top_k=top_k,
        )
    if source == "sql":
        return retrieve_sql_evidence(
            route.sub_query,
            sql_db_path=resources.sql_db_path,
            llm_client=resources.llm_client,
            model=model,
            row_limit=top_k,
        )
    return []


def execute_hybrid_retrieval(
    resolved_query: str,
    routes: list[SubQueryRoute],
    resources: PipelineResources,
    top_k: int = 6,
    top_n: int = 8,
    model: str = "gpt-4o-mini",
) -> list[EvidenceItem]:
    """
    Executes multi-source retrieval concurrently across routed backends with per-source
    exception isolation and automatic vector fallback if specialized sources yield nothing.
    """
    if not routes:
        return []

    raw_candidates: list[EvidenceItem] = []
    tasks: list[tuple[SubQueryRoute, str]] = [
        (route, src) for route in routes for src in route.selected_sources
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(tasks)))) as pool:
        future_map = {
            pool.submit(_run_source_for_route, route, src, resources, top_k, model): (route, src)
            for route, src in tasks
        }
        for future in concurrent.futures.as_completed(future_map):
            route, src = future_map[future]
            try:
                raw_candidates.extend(future.result())
            except Exception as exc:
                logger.warning("Retriever '%s' failed for '%s': %s", src, route.sub_query, exc)

    # Automatic vector fallback if specialized sources (graph/sql) returned no evidence
    if not raw_candidates:
        for route in routes:
            if "vector" not in route.selected_sources and (resources.vector_store is not None or resources.child_index):
                logger.info("No specialized evidence found; executing vector fallback for '%s'.", route.sub_query)
                try:
                    raw_candidates.extend(
                        retrieve_vector_evidence(
                            route.sub_query,
                            vector_store=resources.vector_store,
                            llm_client=resources.llm_client,
                            parent_index=resources.parent_index,
                            child_index=resources.child_index,
                            namespace=resources.namespace,
                            top_k=top_k,
                        )
                    )
                except Exception as exc:
                    logger.warning("Vector fallback failed for '%s': %s", route.sub_query, exc)

    return fuse_and_rerank_evidence(resolved_query, raw_candidates, top_n=top_n)
