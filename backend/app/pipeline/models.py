from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional


SourceType = Literal["vector", "graph", "sql"]
CitationCategory = Literal["internal_document", "graph_entity", "database"]


def extract_json_object(raw_text: str) -> Optional[dict[str, Any]]:
    """Parses the first JSON object found in raw LLM text, or returns None."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


@dataclass
class GuardrailFinding:
    finding_type: str
    action: str
    preview: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.finding_type,
            "action": self.action,
            "match_preview": self.preview,
        }


@dataclass
class GuardrailReport:
    allowed: bool
    blocked: bool
    reason: str
    risk_level: str
    sanitized_query: str
    attack_types: list[str] = field(default_factory=list)
    pii_findings: list[GuardrailFinding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    meta_intent: Optional[str] = None
    user_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "blocked": self.blocked,
            "reason": self.reason,
            "risk_level": self.risk_level,
            "sanitized_query": self.sanitized_query,
            "attack_types": list(self.attack_types),
            "pii_findings": [f.to_dict() for f in self.pii_findings],
            "warnings": list(self.warnings),
            "meta_intent": self.meta_intent,
            "user_message": self.user_message,
        }


@dataclass
class QueryPlan:
    original_query: str
    resolved_query: str
    sub_queries: list[str]
    used_history: bool = False
    truncated: bool = False
    strategy: str = "deterministic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_query": self.original_query,
            "resolved_query": self.resolved_query,
            "sub_queries": list(self.sub_queries),
            "used_history": self.used_history,
            "truncated": self.truncated,
            "strategy": self.strategy,
        }


@dataclass
class SubQueryRoute:
    sub_query: str
    selected_sources: list[SourceType]
    primary_source: SourceType
    reasoning: str
    confidence: str = "medium"

    def to_dict(self) -> dict[str, Any]:
        return {
            "sub_query": self.sub_query,
            "selected_sources": list(self.selected_sources),
            "primary_source": self.primary_source,
            "reasoning": self.reasoning,
            "confidence": self.confidence,
        }


@dataclass
class EvidenceItem:
    evidence_id: str
    source_type: SourceType
    sub_query: str
    text: str
    score: float
    title: str = ""
    source_file: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None
    chunk_id: Optional[str] = None
    parent_id: Optional[str] = None
    entity_names: list[str] = field(default_factory=list)
    relationship_type: Optional[str] = None
    table_name: Optional[str] = None
    sql_query: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_citation(self, index: int) -> dict[str, Any]:
        category: CitationCategory = (
            "internal_document"
            if self.source_type == "vector"
            else "graph_entity"
            if self.source_type == "graph"
            else "database"
        )
        return {
            "index": index,
            "source_type": category,
            "display_label": f"[Evidence {index}]",
            "title": self.title or self.section or "Evidence",
            "source_file": self.source_file,
            "page_number": self.page_number,
            "section": self.section,
            "chunk_text": self.text,
            "entity_names": list(self.entity_names),
            "relationship_type": self.relationship_type,
            "table_name": self.table_name,
            "sql_query": self.sql_query,
            "evidence_id": self.evidence_id,
        }


@dataclass
class SynthesisResult:
    answer_markdown: str
    used_evidence_ids: list[str]
    model_used: str
    fallback_used: bool = False


@dataclass
class VerificationReport:
    verified: bool
    action: Literal["accept", "repair", "rerun_retrieval", "best_effort"]
    faithfulness: float
    answer_relevancy: float
    context_precision: float
    citation_grounding: float
    average_score: float
    verdict: str
    issues: list[str] = field(default_factory=list)
    invalid_citations: list[str] = field(default_factory=list)

    def to_evaluation_dict(self) -> dict[str, Any]:
        return {
            "faithfulness": round(self.faithfulness, 3),
            "answer_relevancy": round(self.answer_relevancy, 3),
            "context_precision": round(self.context_precision, 3),
            "citation_grounding": round(self.citation_grounding, 3),
            "overall_badge": self.verdict,
            "reasoning": "; ".join(self.issues) if self.issues else "Grounded in retrieved evidence.",
        }


@dataclass
class PipelineResources:
    """Container bundling configured storage backends and LLM client for pipeline execution."""

    llm_client: Any = None
    vector_store: Any = None
    parent_index: dict[str, str] = field(default_factory=dict)
    child_index: dict[str, dict[str, Any]] = field(default_factory=dict)
    graph_db_path: Optional[Path] = None
    sql_db_path: Optional[Path] = None
    namespace: str = "default"
