from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend.app.pipeline.models import EvidenceItem, extract_json_object

logger = logging.getLogger(__name__)

_FORBIDDEN_SQL_RE = re.compile(
    r"(?i)\b(insert|update|delete|drop|alter|create|attach|detach|pragma|begin|commit|rollback|replace|truncate|vacuum|reindex)\b"
)
_COMMENT_RE = re.compile(r"(--|/\*|\*/)")


def validate_read_only_sql(sql_query: str) -> str:
    """Enforces single-statement read-only SELECT or WITH SQL without comments or DDL/DML."""
    if not isinstance(sql_query, str) or not sql_query.strip():
        raise ValueError("SQL query is empty.")

    cleaned = sql_query.strip()
    if _COMMENT_RE.search(cleaned):
        raise ValueError("SQL comments are not allowed.")

    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    if len(statements) != 1:
        raise ValueError("Only a single SQL statement is allowed.")

    stmt = statements[0]
    lowered = stmt.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValueError("Only read-only SELECT or WITH queries are allowed.")

    match = _FORBIDDEN_SQL_RE.search(lowered)
    if match:
        raise ValueError(f"Forbidden SQL keyword detected: {match.group(1)}")

    return stmt


def _open_read_only_connection(database_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{database_path.resolve()}?mode=ro", uri=True)

    def _authorizer(action_code: int, _p1: Any, _p2: Any, _db: Any, _trig: Any) -> int:
        if action_code in {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(_authorizer)
    return conn


def inspect_sqlite_schema(database_path: Path | str) -> dict[str, list[str]]:
    """Reads table names and column names from a SQLite database safely in read-only mode."""
    path = Path(database_path)
    if not path.exists():
        return {}

    conn = _open_read_only_connection(path)
    try:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        schema: dict[str, list[str]] = {}
        for table in tables:
            safe_ident = table.replace('"', '""')
            # Authorizer blocks PRAGMA; query column names via zero-row SELECT description
            cursor = conn.execute(f'SELECT * FROM "{safe_ident}" LIMIT 0')
            schema[table] = [desc[0] for desc in (cursor.description or [])]
        return schema
    finally:
        conn.close()


def execute_read_only_sql(
    database_path: Path | str,
    sql_query: str,
    row_limit: int = 25,
) -> dict[str, Any]:
    """Validates and executes a single read-only SQL query against SQLite."""
    path = Path(database_path)
    if not path.exists():
        raise FileNotFoundError(f"SQLite database not found: {path}")

    safe_sql = validate_read_only_sql(sql_query)
    conn = _open_read_only_connection(path)
    try:
        cursor = conn.execute(safe_sql)
        columns = [col[0] for col in (cursor.description or [])]
        rows = cursor.fetchmany(row_limit)
    finally:
        conn.close()

    records = [dict(zip(columns, row)) for row in rows]
    return {
        "validated_sql": safe_sql,
        "columns": columns,
        "rows": records,
        "row_count": len(records),
    }


def _generate_sql_for_query(
    sub_query: str,
    schema: dict[str, list[str]],
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
) -> tuple[str, str]:
    if not schema:
        return "", ""

    schema_text = "\n".join(f"- {tbl}({', '.join(cols)})" for tbl, cols in schema.items())
    if llm_client is not None:
        try:
            resp = llm_client.chat.completions.create(
                model=model,
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Generate a single read-only SQLite SELECT query answering the question using only the given schema.\n"
                            f"Schema:\n{schema_text}\n"
                            'Return JSON: {"sql": str, "target_table": str}.'
                        ),
                    },
                    {"role": "user", "content": sub_query},
                ],
            )
            parsed = extract_json_object(resp.choices[0].message.content or "")
            if parsed and str(parsed.get("sql", "")).strip():
                return str(parsed["sql"]).strip(), str(parsed.get("target_table", ""))
        except Exception as exc:
            logger.debug("LLM text-to-SQL fell back to schema keyword match: %s", exc)

    # Deterministic fallback: pick table with highest keyword overlap against table + column names
    q_words = set(re.findall(r"[a-z0-9_]+", sub_query.lower()))
    best_table = max(
        schema.keys(),
        key=lambda t: len(q_words & set(re.findall(r"[a-z0-9_]+", f"{t} {' '.join(schema[t])}".lower()))),
    )
    safe_ident = best_table.replace('"', '""')
    return f'SELECT * FROM "{safe_ident}" LIMIT 10', best_table


def retrieve_sql_evidence(
    sub_query: str,
    sql_db_path: Path | str | None,
    llm_client: Any = None,
    model: str = "gpt-4o-mini",
    row_limit: int = 10,
) -> list[EvidenceItem]:
    """Generates, validates, and executes read-only SQL against SQLite, returning EvidenceItems."""
    if not sql_db_path:
        return []
    path = Path(sql_db_path)
    if not path.exists():
        return []

    try:
        schema = inspect_sqlite_schema(path)
        if not schema:
            return []
        candidate_sql, target_table = _generate_sql_for_query(sub_query, schema, llm_client=llm_client, model=model)
        if not candidate_sql:
            return []
        result = execute_read_only_sql(path, candidate_sql, row_limit=row_limit)
    except Exception as exc:
        logger.warning("Read-only SQL retrieval failed cleanly: %s", exc)
        return []

    evidence_items: list[EvidenceItem] = []
    for idx, row in enumerate(result["rows"], start=1):
        row_text = ", ".join(f"{k}={v}" for k, v in row.items())
        evidence_items.append(
            EvidenceItem(
                evidence_id=f"sql_{idx}_{abs(hash(row_text)) % 100000}",
                source_type="sql",
                sub_query=sub_query,
                text=row_text,
                score=max(0.6, 1.0 - (idx - 1) * 0.04),
                title=f"SQL row from {target_table or 'database'}",
                table_name=target_table or None,
                sql_query=result["validated_sql"],
                metadata={"row": row, "columns": result["columns"]},
            )
        )
    return evidence_items
