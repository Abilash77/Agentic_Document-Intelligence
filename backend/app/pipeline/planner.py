from __future__ import annotations

import logging
import re
from typing import Any

from backend.app.pipeline.models import QueryPlan, extract_json_object

logger = logging.getLogger(__name__)

MAX_SUB_QUERIES = 3
_FOLLOWUP_HINT_RE = re.compile(r"(?i)\b(it|its|they|their|them|that|those|these|this|same|former|latter|above|previous)\b")


def _deduplicate_queries(queries: list[str], cap: int = MAX_SUB_QUERIES) -> tuple[list[str], bool]:
    seen: set[str] = set()
    unique: list[str] = []
    for q in queries:
        cleaned = str(q).strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(cleaned)
    return unique[:cap], len(unique) > cap


def _heuristic_decompose(query: str, max_sub_queries: int = MAX_SUB_QUERIES) -> tuple[list[str], bool]:
    parts = [p.strip() for p in re.split(r"\s*;\s*|\?\s+(?=[A-Z0-9])", query) if p.strip()]
    if len(parts) == 1 and re.search(r"(?i)\b(?:and also|and explain|and compare|and summarize|and list)\b", query):
        parts = [p.strip() for p in re.split(r"(?i),?\s+\band\s+(?=also|explain|compare|summarize|list|what|which|how)\b", query) if p.strip()]

    normalized = [p if p.endswith(("?", ".")) else f"{p}?" if "?" in query else p for p in parts]
    sub_queries, truncated = _deduplicate_queries(normalized or [query], cap=max_sub_queries)
    return sub_queries or [query], truncated


def resolve_follow_up(
    query: str,
    history: list[dict[str, Any]] | None = None,
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
) -> tuple[str, bool]:
    """Rewrites context-dependent follow-up queries into standalone queries when history is present."""
    if not history or not _FOLLOWUP_HINT_RE.search(query):
        return query, False

    last_turn = history[-1]
    prior_q = str(last_turn.get("resolved_query") or last_turn.get("user_query") or "").strip()
    if not prior_q:
        return query, False

    if llm_client is not None:
        try:
            history_snippet = "\n".join(
                f"User: {t.get('user_query', '')}\nAssistant: {t.get('answer_summary', '')[:250]}"
                for t in history[-3:]
            )
            resp = llm_client.chat.completions.create(
                model=model,
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": 'Rewrite the follow-up question to be self-contained using the chat history. Return JSON: {"resolved_query": str, "used_history": bool}.',
                    },
                    {"role": "user", "content": f"History:\n{history_snippet}\n\nFollow-up: {query}"},
                ],
            )
            parsed = extract_json_object(resp.choices[0].message.content or "")
            if parsed and str(parsed.get("resolved_query", "")).strip():
                return str(parsed["resolved_query"]).strip(), bool(parsed.get("used_history", True))
        except Exception as exc:
            logger.debug("LLM follow-up resolution fell back to heuristic: %s", exc)

    return f"{query.strip()} (Context from prior question: {prior_q})", True


def plan_query(
    query: str,
    conversation_history: list[dict[str, Any]] | None = None,
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
    max_sub_queries: int = MAX_SUB_QUERIES,
) -> QueryPlan:
    """
    Resolves conversational references and decomposes multi-part queries into bounded sub-queries.
    """
    resolved_query, used_history = resolve_follow_up(
        query,
        history=conversation_history,
        llm_client=llm_client,
        model=model,
    )

    if llm_client is not None:
        try:
            resp = llm_client.chat.completions.create(
                model=model,
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"Decompose the user query into at most {max_sub_queries} focused, non-overlapping sub-queries. "
                            'Return JSON: {"sub_queries": [str, ...]}.'
                        ),
                    },
                    {"role": "user", "content": resolved_query},
                ],
            )
            parsed = extract_json_object(resp.choices[0].message.content or "")
            raw_list = parsed.get("sub_queries") if parsed else None
            if isinstance(raw_list, list) and raw_list:
                sub_queries, truncated = _deduplicate_queries([str(x) for x in raw_list], cap=max_sub_queries)
                if sub_queries:
                    return QueryPlan(
                        original_query=query,
                        resolved_query=resolved_query,
                        sub_queries=sub_queries,
                        used_history=used_history,
                        truncated=truncated,
                        strategy="llm",
                    )
        except Exception as exc:
            logger.debug("LLM query decomposition fell back to heuristic: %s", exc)

    sub_queries, truncated = _heuristic_decompose(resolved_query, max_sub_queries=max_sub_queries)
    return QueryPlan(
        original_query=query,
        resolved_query=resolved_query,
        sub_queries=sub_queries,
        used_history=used_history,
        truncated=truncated,
        strategy="heuristic",
    )
