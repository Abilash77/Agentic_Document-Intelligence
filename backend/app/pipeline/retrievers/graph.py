from __future__ import annotations

import gc
import logging
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import kuzu

from backend.app.pipeline.models import EvidenceItem

logger = logging.getLogger(__name__)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "does", "for", "from",
    "how", "in", "includes", "is", "it", "of", "on", "or", "related", "that", "the",
    "their", "to", "was", "what", "which", "who", "with",
}


class KuzuGraphStore:
    """Clean-room wrapper for creating and querying Entity/RELATED_TO graphs in Kuzu."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def connect(self, read_only: bool = False) -> Iterator[kuzu.Connection]:
        if not read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = kuzu.Database(str(self.db_path), read_only=read_only)
        conn = kuzu.Connection(db)
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass
            try:
                db.close()
            except Exception:
                pass
            del conn
            del db
            gc.collect()

    def ensure_schema(self) -> None:
        with self.connect(read_only=False) as conn:
            conn.execute(
                "CREATE NODE TABLE IF NOT EXISTS Entity("
                "id STRING, name STRING, kind STRING, description STRING, "
                "source_file STRING, page INT64, PRIMARY KEY (id))"
            )
            conn.execute(
                "CREATE REL TABLE IF NOT EXISTS RELATED_TO("
                "FROM Entity TO Entity, relation STRING, evidence STRING, "
                "source_file STRING, page INT64)"
            )

    def add_entities_and_relations(
        self,
        entities: list[dict[str, Any]],
        relations: list[dict[str, Any]],
    ) -> None:
        self.ensure_schema()
        with self.connect(read_only=False) as conn:
            for ent in entities:
                conn.execute(
                    "MERGE (e:Entity {id: $id}) "
                    "SET e.name = $name, e.kind = $kind, e.description = $description, "
                    "e.source_file = $source_file, e.page = $page",
                    parameters={
                        "id": str(ent["id"]),
                        "name": str(ent["name"]),
                        "kind": str(ent.get("kind", "entity")),
                        "description": str(ent.get("description", "")),
                        "source_file": str(ent.get("source_file", "")),
                        "page": int(ent.get("page", 1)),
                    },
                )
            for rel in relations:
                conn.execute(
                    "MATCH (a:Entity {id: $src}), (b:Entity {id: $dst}) "
                    "MERGE (a)-[r:RELATED_TO {relation: $relation}]->(b) "
                    "SET r.evidence = $evidence, r.source_file = $source_file, r.page = $page",
                    parameters={
                        "src": str(rel["source_id"]),
                        "dst": str(rel["target_id"]),
                        "relation": str(rel["relation"]),
                        "evidence": str(rel.get("evidence", "")),
                        "source_file": str(rel.get("source_file", "")),
                        "page": int(rel.get("page", 1)),
                    },
                )

    def search_neighborhood(self, terms: list[str], limit: int = 8) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []

        clean_terms = [t.lower().strip() for t in terms if t and len(t.strip()) >= 2]
        if not clean_terms:
            return []

        results: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str, str]] = set()

        with self.connect(read_only=True) as conn:
            for term in clean_terms[:6]:
                res = conn.execute(
                    "MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
                    "WHERE lower(a.name) CONTAINS $term OR lower(b.name) CONTAINS $term "
                    "OR lower(r.relation) CONTAINS $term OR lower(r.evidence) CONTAINS $term "
                    "RETURN a.name, a.kind, r.relation, b.name, b.kind, r.evidence, r.source_file, r.page "
                    "LIMIT $limit",
                    parameters={"term": term, "limit": limit},
                )
                try:
                    while res.has_next():
                        row = res.get_next()
                        key = (str(row[0]), str(row[2]), str(row[3]))
                        if key in seen_keys:
                            continue
                        seen_keys.add(key)
                        results.append(
                            {
                                "source_entity": str(row[0]),
                                "source_kind": str(row[1]),
                                "relation": str(row[2]),
                                "target_entity": str(row[3]),
                                "target_kind": str(row[4]),
                                "evidence": str(row[5] or ""),
                                "source_file": str(row[6] or ""),
                                "page": int(row[7]) if row[7] is not None else None,
                            }
                        )
                finally:
                    res.close()

            if not results:
                for term in clean_terms[:4]:
                    res = conn.execute(
                        "MATCH (e:Entity) "
                        "WHERE lower(e.name) CONTAINS $term OR lower(e.description) CONTAINS $term "
                        "RETURN e.name, e.kind, e.description, e.source_file, e.page LIMIT $limit",
                        parameters={"term": term, "limit": limit},
                    )
                    try:
                        while res.has_next():
                            row = res.get_next()
                            key = (str(row[0]), "ENTITY_NODE", "")
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)
                            results.append(
                                {
                                    "source_entity": str(row[0]),
                                    "source_kind": str(row[1]),
                                    "relation": "ENTITY_MATCH",
                                    "target_entity": "",
                                    "target_kind": "",
                                    "evidence": str(row[2] or ""),
                                    "source_file": str(row[3] or ""),
                                    "page": int(row[4]) if row[4] is not None else None,
                                }
                            )
                    finally:
                        res.close()

        return results[:limit]


def _extract_search_terms(query: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]*", query)
    return [tok for tok in tokens if tok.lower() not in _STOPWORDS and len(tok) >= 2]


def retrieve_graph_evidence(
    sub_query: str,
    graph_db_path: Path | str | None,
    top_k: int = 6,
) -> list[EvidenceItem]:
    """Queries a Kuzu GraphRAG database for entity relationships matching sub_query."""
    if not graph_db_path:
        return []
    path = Path(graph_db_path)
    if not path.exists():
        logger.debug("Kuzu graph database path does not exist: %s", path)
        return []

    terms = _extract_search_terms(sub_query)
    if not terms:
        return []

    try:
        store = KuzuGraphStore(path)
        matches = store.search_neighborhood(terms, limit=top_k)
    except Exception as exc:
        logger.warning("Kuzu graph retrieval failed cleanly: %s", exc)
        return []

    evidence_items: list[EvidenceItem] = []
    for idx, m in enumerate(matches, start=1):
        src = m["source_entity"]
        rel = m["relation"]
        dst = m["target_entity"]
        entity_names = [n for n in (src, dst) if n]
        summary = f"{src} --[{rel}]--> {dst}" if dst else f"{src} ({m['source_kind']})"
        snippet = f"{summary}: {m['evidence']}" if m["evidence"] else summary

        evidence_items.append(
            EvidenceItem(
                evidence_id=f"graph_{idx}_{abs(hash(summary)) % 100000}",
                source_type="graph",
                sub_query=sub_query,
                text=snippet,
                score=max(0.5, 1.0 - (idx - 1) * 0.06),
                title=summary,
                source_file=m["source_file"] or None,
                page_number=m["page"],
                entity_names=entity_names,
                relationship_type=rel,
                metadata=m,
            )
        )
    return evidence_items
