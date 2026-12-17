from __future__ import annotations

import logging
import re
from typing import Any

from backend.app.pipeline.models import QueryPlan, SourceType, SubQueryRoute, extract_json_object

logger = logging.getLogger(__name__)

_SQL_HINT_RE = re.compile(
    r"(?i)\b(sum|total|average|avg|count|rank|top|highest|lowest|compare|growth|margin|revenue|percentage|percent|table|row|rows|how many|how much)\b"
)
_GRAPH_HINT_RE = re.compile(
    r"(?i)\b(relationship|related|connect|connected|link|linked|includes?|belongs to|depends on|subsidiary|partner|entity|entities|segment|graph|between)\b"
)


def _heuristic_route(
    sub_query: str,
    available_sources: set[SourceType],
    sql_schema_summary: str = "",
) -> SubQueryRoute:
    selected: list[SourceType] = []

    if "sql" in available_sources and _SQL_HINT_RE.search(sub_query):
        selected.append("sql")
    if "graph" in available_sources and _GRAPH_HINT_RE.search(sub_query):
        selected.append("graph")

    # Include vector search by default for narrative grounding or when no specialized source matched
    if "vector" in available_sources and ("vector" not in selected or len(selected) == 0 or len(sub_query.split()) > 8):
        if "vector" not in selected:
            selected.append("vector")

    if not selected and available_sources:
        fallback_order: list[SourceType] = ["vector", "graph", "sql"]
        selected = [src for src in fallback_order if src in available_sources][:1]

    if not selected:
        selected = ["vector"]

    primary: SourceType = selected[0]
    reason = f"Heuristic routing selected {selected} from available sources {sorted(available_sources)}."
    if sql_schema_summary and "sql" in selected:
        reason += " SQL schema matched quantitative intent."
    return SubQueryRoute(
        sub_query=sub_query,
        selected_sources=selected,
        primary_source=primary,
        reasoning=reason,
        confidence="medium",
    )


def route_sub_queries(
    plan: QueryPlan,
    available_sources: set[SourceType],
    sql_schema_summary: str = "",
    graph_summary: str = "",
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
) -> list[SubQueryRoute]:
    """
    Routes each sub-query in a QueryPlan across available retrieval backends ('vector', 'graph', 'sql').
    """
    routes: list[SubQueryRoute] = []
    valid_sources = set(available_sources) or {"vector"}

    for sq in plan.sub_queries:
        if llm_client is not None and len(valid_sources) > 1:
            try:
                resp = llm_client.chat.completions.create(
                    model=model,
                    temperature=0,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                f"Select retrieval sources from {sorted(valid_sources)} for the sub-query.\n"
                                f"SQL capabilities: {sql_schema_summary or 'None'}\n"
                                f"Graph capabilities: {graph_summary or 'None'}\n"
                                'Return JSON: {"selected_sources": [str], "primary_source": str, "reasoning": str, "confidence": "high|medium|low"}.'
                            ),
                        },
                        {"role": "user", "content": sq},
                    ],
                )
                parsed = extract_json_object(resp.choices[0].message.content or "")
                if parsed and isinstance(parsed.get("selected_sources"), list):
                    chosen = [s for s in parsed["selected_sources"] if s in valid_sources]
                    if chosen:
                        primary = parsed.get("primary_source") if parsed.get("primary_source") in chosen else chosen[0]
                        routes.append(
                            SubQueryRoute(
                                sub_query=sq,
                                selected_sources=chosen,
                                primary_source=primary,
                                reasoning=str(parsed.get("reasoning", "LLM routed.")),
                                confidence=str(parsed.get("confidence", "high")),
                            )
                        )
                        continue
            except Exception as exc:
                logger.debug("LLM routing fell back to heuristic for sub-query '%s': %s", sq, exc)

        routes.append(_heuristic_route(sq, valid_sources, sql_schema_summary=sql_schema_summary))

    return routes
