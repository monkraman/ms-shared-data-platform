"""UK RPD file parity against the Traces frontend's rpdRules.js (no database needed)."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

from app.modules import fees
from app.modules.reports import uk_rpd
from tests.test_fees import REGISTRY, SKUS

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "seeds" / "khc" / "expected_rpd.json").read_text(encoding="utf-8"))


def test_uk_rpd_matches_frontend_on_khc() -> None:
    calc_out = fees.calculate(copy.deepcopy(SKUS), REGISTRY, ["UK", "DK"], on=date(2026, 11, 30))
    comp_by_id = {c["id"]: c for s in SKUS for c in s["components"]}
    inputs = uk_rpd.rpd_inputs_from_lines(
        calc_out["lines"], org_id="100482", size="L", period="2026-H2", share=0.5, comp_by_id=comp_by_id
    )
    got = uk_rpd.rpd_file(inputs)
    assert got["header"] == EXPECTED["header"]
    assert got["ok"] == EXPECTED["ok"]
    assert got["errors"] == EXPECTED["errors"]
    assert got["rows"] == EXPECTED["rows"]


def test_uk_rpd_valid_csv_and_error_checks() -> None:
    clean = uk_rpd.rpd_file(
        [
            {
                "orgId": "100482",
                "size": "L",
                "period": "2026-H2",
                "activity": "SO",
                "type": "HH",
                "cls": "P1",
                "material": "PL",
                "subtype": "Rigid",
                "kg": 1200,
                "ram": "G",
            }
        ]
    )
    assert clean["ok"] and clean["errors"] == []
    csv_text = uk_rpd.to_csv(clean)
    assert csv_text.startswith("organisation_id,subsidiary_id,")
    assert "100482,,L,2026-H2,SO,HH,P1,PL,Rigid,,,1200,,,G" in csv_text

    bad = uk_rpd.rpd_file([{"orgId": "123", "size": "L", "period": "2026-H2", "type": "HH", "cls": "P1", "kg": 0}])
    assert not bad["ok"]
    cols = {e["column"] for e in bad["errors"]}
    assert {"organisation_id", "packaging_material", "packaging_material_weight"} <= cols
