"""
CSV export formatting for canonical data.
Converts canonical row lists into CSV strings for download/export.
Business logic stays in services; this only handles presentation.
"""

from __future__ import annotations

import csv
import io
from dataclasses import asdict, fields
from typing import Any


def campaigns_to_csv(campaigns: list[Any]) -> str:
    """Convert canonical campaign rows to a CSV string."""
    if not campaigns:
        return ""

    sample = campaigns[0]
    if hasattr(sample, "__dataclass_fields__"):
        headers = [f.name for f in fields(sample)]
        rows = [asdict(c) for c in campaigns]
    elif isinstance(sample, dict):
        headers = list(sample.keys())
        rows = campaigns
    else:
        return ""

    return _write_csv(headers, rows)


def keywords_to_csv(keywords: list[Any]) -> str:
    """Convert canonical keyword rows to a CSV string."""
    if not keywords:
        return ""

    sample = keywords[0]
    if hasattr(sample, "__dataclass_fields__"):
        headers = [f.name for f in fields(sample)]
        rows = [asdict(k) for k in keywords]
    elif isinstance(sample, dict):
        headers = list(sample.keys())
        rows = keywords
    else:
        return ""

    return _write_csv(headers, rows)


def recommendations_to_csv(recommendations: list[Any]) -> str:
    """Flatten recommendations into a CSV with evidence columns."""
    if not recommendations:
        return ""

    flat_rows = []
    all_evidence_keys: set[str] = set()
    for rec in recommendations:
        d = asdict(rec) if hasattr(rec, "__dataclass_fields__") else rec
        evidence = d.get("evidence", {})
        all_evidence_keys.update(evidence.keys())

    evidence_keys = sorted(all_evidence_keys)
    base_headers = ["recommendation_id", "recommendation_type", "expected_impact", "uncertainty"]
    headers = base_headers + evidence_keys

    for rec in recommendations:
        d = asdict(rec) if hasattr(rec, "__dataclass_fields__") else rec
        evidence = d.get("evidence", {})
        row = {h: d.get(h, "") for h in base_headers}
        for ek in evidence_keys:
            row[ek] = evidence.get(ek, "")
        flat_rows.append(row)

    return _write_csv(headers, flat_rows)


def _write_csv(headers: list[str], rows: list[dict]) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return output.getvalue()
