"""Clean-room Agentic RAG pipeline package for Agentic Document Intelligence."""

from backend.app.pipeline.guardrails import detect_meta_intent, sanitize_history, validate_and_inspect_query
from backend.app.pipeline.models import (
    EvidenceItem,
    GuardrailReport,
    PipelineResources,
    QueryPlan,
    SubQueryRoute,
    SynthesisResult,
    VerificationReport,
)
from backend.app.pipeline.orchestrator import build_clean_agent_graph, run_agent_pipeline
from backend.app.pipeline.planner import plan_query, resolve_follow_up
from backend.app.pipeline.router import route_sub_queries
from backend.app.pipeline.synthesis import assemble_context, synthesize_answer
from backend.app.pipeline.verification import format_citations_and_answer, verify_answer

__all__ = [
    "EvidenceItem",
    "GuardrailReport",
    "PipelineResources",
    "QueryPlan",
    "SubQueryRoute",
    "SynthesisResult",
    "VerificationReport",
    "assemble_context",
    "build_clean_agent_graph",
    "detect_meta_intent",
    "format_citations_and_answer",
    "plan_query",
    "resolve_follow_up",
    "route_sub_queries",
    "run_agent_pipeline",
    "sanitize_history",
    "synthesize_answer",
    "validate_and_inspect_query",
    "verify_answer",
]
