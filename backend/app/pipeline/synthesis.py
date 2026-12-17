from __future__ import annotations

import logging
import re
from typing import Any, Optional

from backend.app.pipeline.models import EvidenceItem, SynthesisResult

logger = logging.getLogger(__name__)

_CITATION_REF_RE = re.compile(r"\[(E\d+)\]")


def assemble_context(
    evidence_items: list[EvidenceItem],
    max_chars: int = 8000,
) -> tuple[str, dict[str, EvidenceItem]]:
    """
    Formats retrieved EvidenceItems into labeled [E1], [E2], ... context blocks while
    preserving document, graph, and SQL provenance metadata within max_chars.
    """
    blocks: list[str] = []
    evidence_map: dict[str, EvidenceItem] = {}
    used_chars = 0

    for idx, item in enumerate(evidence_items, start=1):
        label = f"E{idx}"
        meta_parts = [f"source={item.source_type}"]
        if item.source_file:
            meta_parts.append(f"file={item.source_file}")
        if item.page_number is not None:
            meta_parts.append(f"page={item.page_number}")
        if item.section:
            meta_parts.append(f"section={item.section}")
        if item.entity_names:
            meta_parts.append(f"entities={', '.join(item.entity_names)}")
        if item.table_name:
            meta_parts.append(f"table={item.table_name}")

        block = f"[{label}] ({' | '.join(meta_parts)})\n{item.text.strip()}"
        if blocks and used_chars + len(block) > max_chars:
            break
        blocks.append(block)
        evidence_map[label] = item
        used_chars += len(block)

    return "\n\n".join(blocks), evidence_map


def _extractive_fallback(evidence_map: dict[str, EvidenceItem]) -> str:
    if not evidence_map:
        return "I could not find grounded evidence in the available documents or data sources to answer this question."
    lines = ["Based on the retrieved evidence:"]
    for label, item in list(evidence_map.items())[:3]:
        snippet = re.sub(r"\s+", " ", item.text).strip()[:280]
        lines.append(f"- {snippet} [{label}]")
    return "\n".join(lines)


def synthesize_answer(
    query: str,
    evidence_items: list[EvidenceItem],
    llm_client: Any = None,
    model: str = "gpt-4o",
    repair_guidance: Optional[str] = None,
) -> tuple[SynthesisResult, dict[str, EvidenceItem]]:
    """
    Assembles evidence context and synthesizes a grounded Markdown answer with [E<n>] citations.
    Falls back cleanly to extractive evidence synthesis if no LLM client is configured or calls fail.
    """
    context_text, evidence_map = assemble_context(evidence_items)
    if not evidence_map:
        return (
            SynthesisResult(
                answer_markdown="I could not find relevant grounded evidence to answer this question.",
                used_evidence_ids=[],
                model_used="none",
                fallback_used=True,
            ),
            evidence_map,
        )

    if llm_client is not None:
        system_prompt = (
            "You are a factual document intelligence assistant. Answer ONLY using the provided evidence blocks.\n"
            "Cite supporting evidence inline using exact bracket tags like [E1], [E2]. "
            "Do not invent facts, numbers, or citation labels."
        )
        user_content = f"Question: {query}\n\nEvidence:\n{context_text}"
        if repair_guidance:
            user_content += f"\n\nRepair instructions: {repair_guidance}"

        try:
            resp = llm_client.chat.completions.create(
                model=model,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
            )
            answer_md = (resp.choices[0].message.content or "").strip()
            if answer_md:
                cited_labels = [m for m in _CITATION_REF_RE.findall(answer_md) if m in evidence_map]
                used_ids = [evidence_map[lbl].evidence_id for lbl in dict.fromkeys(cited_labels)]
                return (
                    SynthesisResult(
                        answer_markdown=answer_md,
                        used_evidence_ids=used_ids,
                        model_used=model,
                        fallback_used=False,
                    ),
                    evidence_map,
                )
        except Exception as exc:
            logger.warning("LLM synthesis failed; falling back to extractive answer: %s", exc)

    fallback_md = _extractive_fallback(evidence_map)
    cited_labels = [m for m in _CITATION_REF_RE.findall(fallback_md) if m in evidence_map]
    used_ids = [evidence_map[lbl].evidence_id for lbl in dict.fromkeys(cited_labels)]
    return (
        SynthesisResult(
            answer_markdown=fallback_md,
            used_evidence_ids=used_ids,
            model_used="extractive_fallback",
            fallback_used=True,
        ),
        evidence_map,
    )
