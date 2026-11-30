"""Unit tests for horizon readiness and compliance risk computation (T32)."""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

from app.modules.horizon_risk import compute_horizon, compute_risk
from app.modules.models import ComplianceRisk, HorizonLeadClass, HorizonRequirement

ROOT = Path(__file__).resolve().parent.parent


def test_horizon_readiness_and_lead_dates() -> None:
    lead_data = json.loads((ROOT / "seeds" / "regimes" / "horizon_lead.json").read_text(encoding="utf-8"))
    leads = [HorizonLeadClass(**item) for item in lead_data]
    req = HorizonRequirement(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        code="H1",
        regime="UK",
        title="RAM 2027 methodology",
        stage="Published",
        applies_on=date(2027, 1, 1),
        date_label="1 Jan 2027",
        needs=["vendor", "checks", "dry"],
        affects=["A", "B"],
    )
    issues = [
        {"id": "G10", "sku": "A", "status": "open"},
        {"id": "G11", "sku": "B", "status": "open"},
    ]
    out = compute_horizon([req], leads, issues, lead_months=3, on=date(2026, 11, 30))
    assert len(out["requirements"]) == 1
    r = out["requirements"][0]
    assert r["phase"] == "collecting"
    assert r["collect_from"] == "2026-10-01"
    assert r["open_issues"] == 2
    assert r["ready"] < 100
    assert [s["start_by"] for s in r["steps"]] == ["2026-07-01", "2026-11-01", "2026-12-01"]
    assert [s["due_now"] for s in r["steps"]] == [True, True, False]

    # When all issues are closed, readiness is 100%.
    clean = compute_horizon([req], leads, [], lead_months=3, on=date(2026, 11, 30))
    assert clean["requirements"][0]["ready"] == 100


def test_compliance_risk_from_obligations_filings_and_issues() -> None:
    obs = [
        {"id": "O1", "kind": "filing", "regime": "DK", "title": "Q3 report", "date": "2026-11-15", "pct": 100},
        {
            "id": "O3",
            "kind": "filing",
            "regime": "PPWR",
            "title": "Salad Cream DoC",
            "date": "2026-12-15",
            "pct": 62,
            "tone": "red",
            "needs": ["G10"],
        },
        {"id": "O10", "kind": "filing", "regime": "UK", "title": "2026-H2 RPD", "date": "2027-04-01", "pct": 88},
    ]
    filings = [{"obligation_id": "O1", "status": "submitted"}]
    issues = [{"id": "G10", "title": "PFAS missing", "level": "blocked", "status": "open"}]
    risks = [
        ComplianceRisk(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            code="K1",
            obligation_code="O3",
            level="now",
            certainty="In force",
            impact_if_ignored="Cannot place on market",
            why="PFAS missing",
            packs="Salad Cream",
            action_text="Get PFAS cert",
            owner="Maria",
            due_date=date(2026, 11, 30),
            link_to="/compliance/ppwr",
        )
    ]

    out = compute_risk(obs, filings, issues, risks, on=date(2026, 11, 30))
    by_id = {r["id"]: r for r in out["rows"]}
    assert by_id["O1"]["stand"] == "ready"
    assert by_id["O3"]["stand"] == "blocked"
    assert by_id["O3"]["risk"]["id"] == "K1"
    assert by_id["O10"]["stand"] == "later"
    assert [r["id"] for r in out["groups"]["now"]] == ["O3"]
    assert [r["id"] for r in out["groups"]["done"]] == ["O1"]
