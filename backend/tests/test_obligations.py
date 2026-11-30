"""Obligations serialization, iCalendar (.ics) export and seed parity (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

from app.modules.obligations import CalendarReminder, Obligation, WorkspaceObligation, build_ics, serialize_obligation

ROOT = Path(__file__).resolve().parent.parent


def test_build_ics_and_serialize() -> None:
    ob = Obligation(id="O1", regime="DK", kind="filing", title="Q3 report", to_whom="VANA PRO", route="/compliance/dk")
    w = WorkspaceObligation(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        obligation_id="O1",
        due_date=date(2026, 11, 15),
        owner="Anna",
        status="Ready",
        tone="green",
        pct=100,
        obligation=ob,
    )
    rem = CalendarReminder(
        id=uuid.uuid4(),
        tenant_id=w.tenant_id,
        date=date(2026, 11, 10),
        title="Internal review",
        note="Check weights",
    )
    ser = serialize_obligation(w)
    assert ser["date"] == "2026-11-15" and ser["title"] == "Q3 report"
    ics = build_ics([ser], [{"id": str(rem.id), "date": "2026-11-10", "title": rem.title, "note": rem.note}])
    assert "BEGIN:VCALENDAR" in ics
    assert "DTSTART;VALUE=DATE:20261115" in ics
    assert "SUMMARY:Q3 report" in ics
    assert "SUMMARY:Internal review" in ics
    assert "END:VCALENDAR" in ics


def test_khc_obligations_seed_has_18_obligations_and_filing_history() -> None:
    plat = json.loads((ROOT / "seeds" / "regimes" / "obligations.json").read_text(encoding="utf-8"))
    khc = json.loads((ROOT / "seeds" / "khc" / "obligations.json").read_text(encoding="utf-8"))
    assert len(plat) == 18 and len(khc["obligations"]) == 18
    by_id = {o["id"]: o for o in khc["obligations"]}
    assert by_id["O10"]["last"]["receipt"] == "RPD-2025-H2-388104"
    assert by_id["O7"]["last"]["invoice"] == "VANA-INV-2026-0112"
