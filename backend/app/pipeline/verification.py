from __future__ import annotations

import logging
import re
from typing import Any, Optional

from backend.app.pipeline.models import EvidenceItem, SynthesisResult, VerificationReport, extract_json_object

logger = logging.getLogger(__name__)

_CITATION_REF_RE = re.compile(r"\[(E\d+)\]")
_WORD_RE = re.compile(r"[a-z0-9]{3,}")


def _token_overlap(text_a: str, text_b: str) -> float:
    tokens_a = set(_WORD_RE.findall(text_a.lower()))
    tokens_b = set(_WORD_RE.findall(text_b.lower()))
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a)


def verify_answer(
    query: str,
    synthesis: SynthesisResult,
    evidence_map: dict[str, EvidenceItem],
    retry_state: Optional[dict[str, int]] = None,
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
    max_repairs: int = 1,
    max_reruns: int = 1,
    max_total_rounds: int = 2,
) -> VerificationReport:
    """
    Verifies citation validity, claim-to-evidence grounding, query relevance, and selects
    a bounded quality-gate action ('accept', 'repair', 'rerun_retrieval', or 'best_effort').
    """
    state = retry_state or {"total_rounds": 0, "repairs_used": 0, "reruns_used": 0}
    answer = synthesis.answer_markdown or ""
    raw_refs = _CITATION_REF_RE.findall(answer)
    invalid_citations = [ref for ref in raw_refs if ref not in evidence_map]
    valid_refs = [ref for ref in raw_refs if ref in evidence_map]

    issues: list[str] = []
    if not evidence_map:
        issues.append("No retrieved evidence available.")
        citation_grounding = 0.0
        faithfulness = 0.0
        context_precision = 0.0
    else:
        combined_evidence = " ".join(item.text for item in evidence_map.values())
        faithfulness = min(1.0, _token_overlap(answer, combined_evidence) * 1.35) if answer else 0.0
        context_precision = min(1.0, _token_overlap(query, combined_evidence) * 1.25)
        if not raw_refs:
            issues.append("Answer lacks inline [En] citation markers.")
            citation_grounding = 0.2
        elif invalid_citations:
            issues.append(f"Answer contains invalid citation marker(s): {sorted(set(invalid_citations))}")
            citation_grounding = max(0.0, len(valid_refs) / len(raw_refs))
        else:
            citation_grounding = 1.0

    answer_relevancy = min(1.0, _token_overlap(query, answer) * 1.4) if answer else 0.0

    if llm_client is not None and evidence_map and answer:
        try:
            evidence_preview = "\n".join(f"[{k}] {v.text[:300]}" for k, v in list(evidence_map.items())[:5])
            resp = llm_client.chat.completions.create(
                model=model,
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Score groundedness and relevance from 0.0 to 1.0. "
                            'Return JSON: {"faithfulness": float, "answer_relevancy": float, "issues": [str]}.'
                        ),
                    },
                    {"role": "user", "content": f"Query: {query}\nAnswer: {answer}\nEvidence:\n{evidence_preview}"},
                ],
            )
            parsed = extract_json_object(resp.choices[0].message.content or "")
            if parsed:
                if isinstance(parsed.get("faithfulness"), (int, float)):
                    faithfulness = max(0.0, min(1.0, (faithfulness + float(parsed["faithfulness"])) / 2.0))
                if isinstance(parsed.get("answer_relevancy"), (int, float)):
                    answer_relevancy = max(0.0, min(1.0, (answer_relevancy + float(parsed["answer_relevancy"])) / 2.0))
                if isinstance(parsed.get("issues"), list):
                    issues.extend(str(x) for x in parsed["issues"] if str(x).strip())
        except Exception as exc:
            logger.debug("Optional LLM verification skipped: %s", exc)

    avg = round((faithfulness + answer_relevancy + context_precision + citation_grounding) / 4.0, 3)

    # Bounded decision gate
    budget_exhausted = state.get("total_rounds", 0) >= max_total_rounds
    if not evidence_map:
        if state.get("reruns_used", 0) < max_reruns and not budget_exhausted:
            action = "rerun_retrieval"
        else:
            action = "best_effort"
    elif (invalid_citations or (not valid_refs and faithfulness >= 0.35)) and state.get("repairs_used", 0) < max_repairs and not budget_exhausted:
        action = "repair"
    elif avg < 0.45 and state.get("reruns_used", 0) < max_reruns and not budget_exhausted:
        action = "rerun_retrieval"
    elif avg >= 0.55 and not invalid_citations and bool(valid_refs):
        action = "accept"
    else:
        action = "best_effort"

    verified = action == "accept"
    verdict = "PASS" if verified else ("WARN" if action == "best_effort" and evidence_map else "NEEDS_REVIEW")
    return VerificationReport(
        verified=verified,
        action=action,
        faithfulness=faithfulness,
        answer_relevancy=answer_relevancy,
        context_precision=context_precision,
        citation_grounding=citation_grounding,
        average_score=avg,
        verdict=verdict,
        issues=issues,
        invalid_citations=invalid_citations,
    )


def format_citations_and_answer(
    answer_markdown: str,
    evidence_map: dict[str, EvidenceItem],
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """
    Rewrites valid [En] tags into sequential [Evidence 1]..[Evidence K] markers, removes
    fabricated markers, and produces typed Citation dicts with provenance metadata.
    """
    ordered_labels: list[str] = []
    seen: set[str] = set()
    formatted = answer_markdown

    for match in _CITATION_REF_RE.finditer(answer_markdown):
        label = match.group(1)
        if label not in evidence_map:
            formatted = formatted.replace(f"[{label}]", "")
            continue
        if label not in seen:
            seen.add(label)
            ordered_labels.append(label)

    citations: list[dict[str, Any]] = []
    sources_used: set[str] = set()

    for idx, label in enumerate(ordered_labels, start=1):
        item = evidence_map[label]
        formatted = formatted.replace(f"[{label}]", f"[Evidence {idx}]")
        citations.append(item.to_citation(idx))
        sources_used.add(item.source_type)

    return formatted.strip(), citations, sorted(sources_used)
