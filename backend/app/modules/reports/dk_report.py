"""Denmark EPR / VANA PRO & DPA report CSV generator (B6 T24)."""

from __future__ import annotations

import csv
import io
from typing import Any

DK_COLUMNS = [
    "sku",
    "product_name",
    "component_id",
    "component_name",
    "packaging_level",
    "material",
    "dk_material",
    "dk_rating",
    "units",
    "kg",
    "base_rate_dkk",
    "modulation",
    "rate_dkk",
    "fee_dkk",
]


def build_dk_rows(snapshot: dict[str, Any]) -> list[list[Any]]:
    """Extract Denmark fee lines from a locked dataset snapshot."""
    comp_by_id = {c["id"]: c for s in snapshot.get("catalogue", {}).get("skus", []) for c in s.get("components", [])}
    rows: list[list[Any]] = []
    for line in (snapshot.get("fees") or {}).get("lines", []):
        if "dk" not in line:
            continue
        dk = line["dk"]
        c = comp_by_id.get(line["id"], {})
        rows.append(
            [
                line["sku"],
                line.get("skuName") or "",
                line["id"],
                line.get("name") or "",
                c.get("level") or line.get("level") or "",
                line.get("material") or "",
                dk.get("material") or "",
                dk.get("rating") or "",
                round(dk.get("units", 0), 2),
                round(dk.get("kg", 0), 4),
                round(dk.get("base", 0), 4),
                round(dk.get("mod", 0), 4),
                round(dk.get("rate", 0), 4),
                round(dk.get("fee", 0), 2),
            ]
        )
    return rows


def to_csv(snapshot: dict[str, Any]) -> tuple[str, int]:
    rows = build_dk_rows(snapshot)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(DK_COLUMNS)
    w.writerows(rows)
    return buf.getvalue(), len(rows)
