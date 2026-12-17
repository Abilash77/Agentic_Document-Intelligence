from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import END, StateGraph

from backend.app.pipeline.guardrails import sanitize_history, validate_and_inspect_query
from backend.app.pipeline.models import (
    EvidenceItem,
    GuardrailReport,
    PipelineResources,
    QueryPlan,
    SourceType,
    SubQueryRoute,
    SynthesisResult,
    VerificationReport,
)
from backend.app.pipeline.planner import plan_query
from backend.app.pipeline.retrievers.hybrid import execute_hybrid_retrieval
from backend.app.pipeline.retrievers.sql import inspect_sqlite_schema
from backend.app.pipeline.router import route_sub_queries
from backend.app.pipeline.synthesis import synthesize_answer
from backend.app.pipeline.verification import format_citations_and_answer, verify_answer

logger = logging.getLogger(__name__)


class AgentPipelineState(TypedDict, total=False):
    query: str
    conversation_history: list[dict[str, Any]]
    resources: PipelineResources
    emit_event: Optional[Callable[[str, str], None]]
    pipeline_model: str
    answer_model: str

    guardrail_report: GuardrailReport
    query_plan: QueryPlan
    routes: list[SubQueryRoute]
    evidence_items: list[EvidenceItem]
    evidence_map: dict[str, EvidenceItem]
    synthesis: SynthesisResult
    verification: VerificationReport

    retry_state: dict[str, int]
    runtime_history: list[dict[str, Any]]
    events: list[dict[str, str]]
    final_payload: dict[str, Any]


def _record_event(state: AgentPipelineState, component: str, message: str) -> None:
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "component": component,
        "data": message,
    }
    events = state.setdefault("events", [])
    events.append(event)
    cb = state.get("emit_event")
    if callable(cb):
        try:
            cb(component, message)
        except Exception as exc:
            logger.debug("Telemetry callback error ignored: %s", exc)


def _available_sources(resources: PipelineResources) -> tuple[set[SourceType], str]:
    sources: set[SourceType] = set()
    sql_summary = ""
    if resources.vector_store is not None or resources.child_index:
        sources.add("vector")
    if resources.graph_db_path and resources.graph_db_path.exists():
        sources.add("graph")
    if resources.sql_db_path and resources.sql_db_path.exists():
        sources.add("sql")
        try:
            schema = inspect_sqlite_schema(resources.sql_db_path)
            sql_summary = ", ".join(f"{t}({', '.join(cols)})" for t, cols in schema.items())
        except Exception:
            sql_summary = ""
    if not sources:
        sources.add("vector")
    return sources, sql_summary


def _build_meta_response(query: str, meta_intent: str, history: list[dict[str, Any]]) -> str:
    if meta_intent == "previous_question":
        return f'Your previous question was: "{history[-1]["user_query"]}"' if history else "No earlier question is in chat history."
    if meta_intent == "previous_answer":
        return f'Your previous answer was: "{history[-1]["answer_summary"]}"' if history else "No earlier answer is in chat history."
    if not history:
        return "No earlier conversation turns are available to summarize."
    lines = [f'- Q: "{t["user_query"]}" -> A: "{t["answer_summary"]}"' for t in history[-5:]]
    return "Recent conversation recap:\n" + "\n".join(lines)


def _guardrails_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    safe_history = sanitize_history(state.get("conversation_history"))
    report = validate_and_inspect_query(
        state["query"],
        llm_client=resources.llm_client,
        model=state.get("pipeline_model", "gpt-4o-mini"),
    )
    if report.pii_findings:
        _record_event(state, "Guardrails", f"Redacted {len(report.pii_findings)} sensitive item(s).")
    if report.blocked:
        _record_event(state, "Guardrails", f"Blocked query: {report.reason}")
    elif report.meta_intent:
        _record_event(state, "Conversation Memory", f"Detected meta-intent: {report.meta_intent}")
    else:
        _record_event(state, "Guardrails", "Query passed safety inspection.")

    return {
        "conversation_history": safe_history,
        "guardrail_report": report,
    }


def _planner_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    sanitized = state["guardrail_report"].sanitized_query
    plan = plan_query(
        sanitized,
        conversation_history=state.get("conversation_history"),
        llm_client=resources.llm_client,
        model=state.get("pipeline_model", "gpt-4o-mini"),
    )
    _record_event(state, "Planner", f"Prepared {len(plan.sub_queries)} sub-query(ies) ({plan.strategy}).")
    return {"query_plan": plan}


def _router_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    sources, sql_summary = _available_sources(resources)
    routes = route_sub_queries(
        state["query_plan"],
        available_sources=sources,
        sql_schema_summary=sql_summary,
        llm_client=resources.llm_client,
        model=state.get("pipeline_model", "gpt-4o-mini"),
    )
    summary = "; ".join(f"{r.sub_query[:40]} -> {','.join(r.selected_sources)}" for r in routes)
    _record_event(state, "Router", f"Selected routes: {summary}")
    return {"routes": routes}


def _retrieve_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    plan = state["query_plan"]
    items = execute_hybrid_retrieval(
        resolved_query=plan.resolved_query,
        routes=state["routes"],
        resources=resources,
        top_k=6,
        top_n=8,
        model=state.get("pipeline_model", "gpt-4o-mini"),
    )
    _record_event(state, "Retriever", f"Retrieved {len(items)} deduplicated evidence item(s).")
    return {"evidence_items": items}


def _synthesize_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    plan = state["query_plan"]
    synthesis, evidence_map = synthesize_answer(
        query=plan.resolved_query,
        evidence_items=state.get("evidence_items", []),
        llm_client=resources.llm_client,
        model=state.get("answer_model", "gpt-4o"),
    )
    _record_event(state, "Synthesizer", f"Generated draft answer using {synthesis.model_used}.")
    return {"synthesis": synthesis, "evidence_map": evidence_map}


def _verify_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    retry_state = dict(state.get("retry_state") or {"total_rounds": 0, "repairs_used": 0, "reruns_used": 0})
    history = list(state.get("runtime_history") or [])

    report = verify_answer(
        query=state["query_plan"].resolved_query,
        synthesis=state["synthesis"],
        evidence_map=state.get("evidence_map", {}),
        retry_state=retry_state,
        llm_client=resources.llm_client,
        model=state.get("pipeline_model", "gpt-4o-mini"),
    )
    history.append(
        {
            "round": retry_state.get("total_rounds", 0),
            "action": report.action,
            "verdict": report.verdict,
            "average_score": report.average_score,
        }
    )
    _record_event(state, "Verification", f"Action={report.action}, Verdict={report.verdict}, Score={report.average_score}")

    if report.action == "rerun_retrieval":
        retry_state["total_rounds"] = retry_state.get("total_rounds", 0) + 1
        retry_state["reruns_used"] = retry_state.get("reruns_used", 0) + 1

    return {"verification": report, "retry_state": retry_state, "runtime_history": history}


def _repair_node(state: AgentPipelineState) -> dict[str, Any]:
    resources = state["resources"]
    retry_state = dict(state["retry_state"])
    retry_state["total_rounds"] = retry_state.get("total_rounds", 0) + 1
    retry_state["repairs_used"] = retry_state.get("repairs_used", 0) + 1

    issues_text = "; ".join(state["verification"].issues) or "Cite valid [En] tags for every factual claim."
    synthesis, evidence_map = synthesize_answer(
        query=state["query_plan"].resolved_query,
        evidence_items=state.get("evidence_items", []),
        llm_client=resources.llm_client,
        model=state.get("answer_model", "gpt-4o"),
        repair_guidance=issues_text,
    )
    _record_event(state, "Repair", "Executed bounded answer repair.")
    return {"synthesis": synthesis, "evidence_map": evidence_map, "retry_state": retry_state}


def _final_assembly_node(state: AgentPipelineState) -> dict[str, Any]:
    g_report = state["guardrail_report"]

    if g_report.blocked:
        return {
            "final_payload": {
                "status": "blocked",
                "answer": g_report.user_message,
                "citations": [],
                "evaluation": {"overall_badge": "BLOCKED", "reasoning": g_report.reason},
                "sources_used": [],
                "original_query": state["query"],
                "resolved_query": g_report.sanitized_query,
                "guardrails": g_report.to_dict(),
                "events": state.get("events", []),
                "runtime_history": [],
            }
        }

    if g_report.meta_intent:
        answer = _build_meta_response(g_report.sanitized_query, g_report.meta_intent, state.get("conversation_history", []))
        return {
            "final_payload": {
                "status": "ok",
                "answer": answer,
                "citations": [],
                "evaluation": {"overall_badge": "N/A", "reasoning": "Answered from conversation history."},
                "sources_used": ["conversation_memory"],
                "original_query": state["query"],
                "resolved_query": g_report.sanitized_query,
                "guardrails": g_report.to_dict(),
                "events": state.get("events", []),
                "runtime_history": [{"round": 0, "action": "conversation_meta"}],
            }
        }

    formatted_answer, citations, sources_used = format_citations_and_answer(
        state["synthesis"].answer_markdown,
        state.get("evidence_map", {}),
    )
    v_report = state["verification"]
    plan = state["query_plan"]
    _record_event(state, "Final Assembly", f"Completed with {len(citations)} citation(s).")

    return {
        "final_payload": {
            "status": "ok",
            "answer": formatted_answer,
            "citations": citations,
            "evaluation": v_report.to_evaluation_dict(),
            "sources_used": sources_used,
            "original_query": state["query"],
            "resolved_query": plan.resolved_query,
            "plan": plan.to_dict(),
            "routes": [r.to_dict() for r in state.get("routes", [])],
            "guardrails": g_report.to_dict(),
            "events": state.get("events", []),
            "runtime_history": state.get("runtime_history", []),
        }
    }


def _route_after_guardrails(state: AgentPipelineState) -> str:
    report = state["guardrail_report"]
    if report.blocked or report.meta_intent:
        return "final_assembly"
    return "planner"


def _route_after_verification(state: AgentPipelineState) -> str:
    action = state["verification"].action
    if action == "repair":
        return "repair"
    if action == "rerun_retrieval":
        return "retrieve"
    return "final_assembly"


def build_clean_agent_graph():
    """Compiles the clean-room LangGraph StateGraph for multi-source RAG orchestration."""
    graph = StateGraph(AgentPipelineState)
    graph.add_node("guardrails", _guardrails_node)
    graph.add_node("planner", _planner_node)
    graph.add_node("router", _router_node)
    graph.add_node("retrieve", _retrieve_node)
    graph.add_node("synthesize", _synthesize_node)
    graph.add_node("verify", _verify_node)
    graph.add_node("repair", _repair_node)
    graph.add_node("final_assembly", _final_assembly_node)

    graph.set_entry_point("guardrails")
    graph.add_conditional_edges(
        "guardrails",
        _route_after_guardrails,
        {"final_assembly": "final_assembly", "planner": "planner"},
    )
    graph.add_edge("planner", "router")
    graph.add_edge("router", "retrieve")
    graph.add_edge("retrieve", "synthesize")
    graph.add_edge("synthesize", "verify")
    graph.add_conditional_edges(
        "verify",
        _route_after_verification,
        {"repair": "repair", "retrieve": "retrieve", "final_assembly": "final_assembly"},
    )
    graph.add_edge("repair", "verify")
    graph.add_edge("final_assembly", END)
    return graph.compile()


def run_agent_pipeline(
    query: str,
    resources: PipelineResources,
    conversation_history: Optional[list[dict[str, Any]]] = None,
    emit_event: Optional[Callable[[str, str], None]] = None,
    pipeline_model: str = "gpt-4o-mini",
    answer_model: str = "gpt-4o",
) -> dict[str, Any]:
    """
    Executes the clean-room Agentic RAG pipeline via compiled LangGraph StateGraph,
    with automatic sequential fallback if ADI_USE_LANGGRAPH is disabled or graph invocation fails.
    """
    initial_state: AgentPipelineState = {
        "query": query,
        "conversation_history": list(conversation_history or []),
        "resources": resources,
        "emit_event": emit_event,
        "pipeline_model": pipeline_model,
        "answer_model": answer_model,
        "retry_state": {"total_rounds": 0, "repairs_used": 0, "reruns_used": 0},
        "runtime_history": [],
        "events": [],
    }

    use_langgraph = os.getenv("ADI_USE_LANGGRAPH", "true").strip().lower() in {"1", "true", "yes"}
    if use_langgraph:
        try:
            compiled = build_clean_agent_graph()
            final_state = compiled.invoke(initial_state, config={"recursion_limit": 20})
            if final_state.get("final_payload"):
                return final_state["final_payload"]
        except Exception as exc:
            logger.warning("LangGraph execution failed; falling back to sequential pipeline: %s", exc)

    # Sequential fallback matching exact node semantics
    state: AgentPipelineState = dict(initial_state)
    state.update(_guardrails_node(state))
    if _route_after_guardrails(state) == "final_assembly":
        return _final_assembly_node(state)["final_payload"]

    state.update(_planner_node(state))
    state.update(_router_node(state))
    for _ in range(3):
        state.update(_retrieve_node(state))
        state.update(_synthesize_node(state))
        state.update(_verify_node(state))
        next_step = _route_after_verification(state)
        if next_step == "repair":
            state.update(_repair_node(state))
            state.update(_verify_node(state))
            break
        if next_step != "retrieve":
            break
    return _final_assembly_node(state)["final_payload"]
