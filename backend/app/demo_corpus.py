from __future__ import annotations

import csv
import mimetypes
import sqlite3
from pathlib import Path
from typing import Any

from backend.app.pipeline.retrievers.graph import KuzuGraphStore

SYNTHETIC_BRIEF_MD = """# ApexNova Cloud Systems — FY2026 Operational & Financial Brief

## 1. Executive Summary
ApexNova Cloud Systems operates an enterprise AI infrastructure and data platform serving regulated financial and healthcare customers. In FY2026, total revenue grew 26.4% year-over-year to $4,820 million, driven by distributed vector indexing and governed SQL analytics.

## 2. Operating Segments and Products
ApexNova organizes operations across three reportable segments:
- **Core Cloud**: Operates **NovaVector**, a high-throughput semantic storage engine, and managed Kubernetes compute clusters. FY2026 revenue reached $2,450 million with 29.0% growth.
- **Edge AI**: Delivers on-premise model inference appliances and **PulseGraph**, a real-time entity-relationship intelligence graph. FY2026 revenue reached $1,420 million with 31.5% growth.
- **DataMesh**: Provides **ShieldSQL**, a zero-trust read-only federated query layer for structured warehouse tables. FY2026 revenue reached $950 million with 14.0% growth.

## 3. Infrastructure Strategy & Capital Allocation
Management prioritized local-first privacy deployments using quantized Llama-class inference alongside sovereign vector stores. Capital expenditures totaled $610 million to expand regional inference pods in North America and Europe.
"""

SYNTHETIC_METRICS_ROWS = [
    {"fiscal_year": 2026, "segment": "Core Cloud", "revenue_million": 2450.0, "operating_margin_pct": 34.2, "yoy_growth_pct": 29.0, "flagship_product": "NovaVector"},
    {"fiscal_year": 2026, "segment": "Edge AI", "revenue_million": 1420.0, "operating_margin_pct": 27.8, "yoy_growth_pct": 31.5, "flagship_product": "PulseGraph"},
    {"fiscal_year": 2026, "segment": "DataMesh", "revenue_million": 950.0, "operating_margin_pct": 41.0, "yoy_growth_pct": 14.0, "flagship_product": "ShieldSQL"},
    {"fiscal_year": 2025, "segment": "Core Cloud", "revenue_million": 1899.2, "operating_margin_pct": 32.1, "yoy_growth_pct": 24.0, "flagship_product": "NovaVector"},
    {"fiscal_year": 2025, "segment": "Edge AI", "revenue_million": 1079.8, "operating_margin_pct": 24.5, "yoy_growth_pct": 28.4, "flagship_product": "PulseGraph"},
    {"fiscal_year": 2025, "segment": "DataMesh", "revenue_million": 833.3, "operating_margin_pct": 39.2, "yoy_growth_pct": 11.8, "flagship_product": "ShieldSQL"},
]

SYNTHETIC_ENTITIES = [
    {"id": "org_apexnova", "name": "ApexNova Cloud Systems", "kind": "organization", "description": "Enterprise AI infrastructure and data platform", "source_file": "apexnova_fy2026_brief.md", "page": 1},
    {"id": "seg_core_cloud", "name": "Core Cloud", "kind": "segment", "description": "Managed cloud compute and semantic storage", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"id": "seg_edge_ai", "name": "Edge AI", "kind": "segment", "description": "On-premise model inference and graph intelligence", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"id": "seg_datamesh", "name": "DataMesh", "kind": "segment", "description": "Zero-trust federated SQL analytics", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"id": "prod_novavector", "name": "NovaVector", "kind": "product", "description": "Distributed vector storage engine", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"id": "prod_pulsegraph", "name": "PulseGraph", "kind": "product", "description": "Real-time entity-relationship intelligence graph", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"id": "prod_shieldsql", "name": "ShieldSQL", "kind": "product", "description": "Read-only federated SQL query engine", "source_file": "apexnova_fy2026_brief.md", "page": 2},
]

SYNTHETIC_RELATIONS = [
    {"source_id": "org_apexnova", "target_id": "seg_core_cloud", "relation": "OPERATES_SEGMENT", "evidence": "ApexNova operates Core Cloud.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"source_id": "org_apexnova", "target_id": "seg_edge_ai", "relation": "OPERATES_SEGMENT", "evidence": "ApexNova operates Edge AI.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"source_id": "org_apexnova", "target_id": "seg_datamesh", "relation": "OPERATES_SEGMENT", "evidence": "ApexNova operates DataMesh.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"source_id": "seg_core_cloud", "target_id": "prod_novavector", "relation": "PROVIDES_PRODUCT", "evidence": "Core Cloud operates NovaVector.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"source_id": "seg_edge_ai", "target_id": "prod_pulsegraph", "relation": "PROVIDES_PRODUCT", "evidence": "Edge AI delivers PulseGraph.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
    {"source_id": "seg_datamesh", "target_id": "prod_shieldsql", "relation": "PROVIDES_PRODUCT", "evidence": "DataMesh provides ShieldSQL.", "source_file": "apexnova_fy2026_brief.md", "page": 2},
]


def ensure_synthetic_demo_assets(demo_root: Path) -> dict[str, Any]:
    """
    Generates fresh synthetic demo files (Markdown brief, CSV table, SQLite DB, Kuzu Graph)
    under demo_root. Entirely original synthetic data created for this clean-room project.
    """
    demo_root.mkdir(parents=True, exist_ok=True)
    brief_path = demo_root / "apexnova_fy2026_brief.md"
    csv_path = demo_root / "apexnova_segment_metrics.csv"
    sqlite_path = demo_root / "apexnova_metrics.sqlite"
    kuzu_path = demo_root / "apexnova_kuzu_db"

    if not brief_path.exists():
        brief_path.write_text(SYNTHETIC_BRIEF_MD, encoding="utf-8")

    if not csv_path.exists():
        fieldnames = list(SYNTHETIC_METRICS_ROWS[0].keys())
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(SYNTHETIC_METRICS_ROWS)

    if not sqlite_path.exists():
        conn = sqlite3.connect(sqlite_path)
        try:
            conn.execute(
                "CREATE TABLE segment_financials ("
                "fiscal_year INTEGER, segment TEXT, revenue_million REAL, "
                "operating_margin_pct REAL, yoy_growth_pct REAL, flagship_product TEXT)"
            )
            conn.executemany(
                "INSERT INTO segment_financials VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        r["fiscal_year"],
                        r["segment"],
                        r["revenue_million"],
                        r["operating_margin_pct"],
                        r["yoy_growth_pct"],
                        r["flagship_product"],
                    )
                    for r in SYNTHETIC_METRICS_ROWS
                ],
            )
            conn.commit()
        finally:
            conn.close()

    if not kuzu_path.exists():
        graph_store = KuzuGraphStore(kuzu_path)
        graph_store.add_entities_and_relations(SYNTHETIC_ENTITIES, SYNTHETIC_RELATIONS)

    asset_catalog = {
        "document:apexnova_fy2026_brief": {
            "asset_id": "document:apexnova_fy2026_brief",
            "label": "ApexNova FY2026 Brief (Markdown)",
            "path": brief_path,
            "filename": brief_path.name,
            "media_type": mimetypes.guess_type(brief_path.name)[0] or "text/markdown",
            "kind": "document",
        },
        "dataset:apexnova_segment_metrics": {
            "asset_id": "dataset:apexnova_segment_metrics",
            "label": "ApexNova Segment Metrics (CSV)",
            "path": csv_path,
            "filename": csv_path.name,
            "media_type": "text/csv",
            "kind": "dataset",
        },
    }

    graph_payload = {
        "nodes": [
            {
                "id": e["id"],
                "name": e["name"],
                "type": e["kind"],
                "description": e["description"],
                "source_file": e["source_file"],
                "page": e["page"],
            }
            for e in SYNTHETIC_ENTITIES
        ],
        "edges": [
            {
                "id": f"edge_{idx}",
                "source": r["source_id"],
                "target": r["target_id"],
                "relationship": r["relation"],
                "evidence": r["evidence"],
            }
            for idx, r in enumerate(SYNTHETIC_RELATIONS, start=1)
        ],
        "graph_summary": {
            "node_count": len(SYNTHETIC_ENTITIES),
            "edge_count": len(SYNTHETIC_RELATIONS),
            "max_page": 3,
        },
    }

    demo_corpus_metadata = {
        "corpus_id": "apexnova_fy2026_synthetic",
        "document": {
            "title": "ApexNova Cloud Systems — FY2026 Operational & Financial Brief",
            "issuer": "ApexNova Cloud Systems (Synthetic Demo)",
            "fiscal_period": "FY2026",
            "download": {
                "asset_id": "document:apexnova_fy2026_brief",
                "label": "Download Brief",
                "file_name": brief_path.name,
                "download_path": "/api/v1/demo-assets/document:apexnova_fy2026_brief",
            },
        },
        "dataset": {
            "display_name": "ApexNova Segment Financials (Synthetic)",
            "synthetic": True,
            "tables": [
                {
                    "table_name": "segment_financials",
                    "download": {
                        "asset_id": "dataset:apexnova_segment_metrics",
                        "label": "Download CSV",
                        "file_name": csv_path.name,
                        "download_path": "/api/v1/demo-assets/dataset:apexnova_segment_metrics",
                    },
                }
            ],
        },
    }

    return {
        "brief_path": brief_path,
        "csv_path": csv_path,
        "sqlite_path": sqlite_path,
        "kuzu_path": kuzu_path,
        "asset_catalog": asset_catalog,
        "graph_payload": graph_payload,
        "demo_corpus_metadata": demo_corpus_metadata,
    }
