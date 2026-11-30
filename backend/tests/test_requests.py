"""Data requests serialization and KHC seed parity (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app.quality.notifications import REMIND_EVERY_DAYS, check_reminders
from app.quality.requests import DataRequest, DataRequestAnswer, serialize

ROOT = Path(__file__).resolve().parent.parent


def test_serialize_request_with_answers() -> None:
    now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    req = DataRequest(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        target_type="vendor",
        target="V-FILM",
        kind="missing_data",
        items=[{"key": "A1|material_split", "rid": "A1", "field": "material_split"}],
        status="sent",
        sent_at=now,
    )
    req.answers = [
        DataRequestAnswer(
            id=uuid.uuid4(),
            tenant_id=req.tenant_id,
            request_id=req.id,
            rid="A1",
            field="material_split",
            value="PP 90 · EVOH 10",
            answered_by="qa@vfilm.example",
            created_at=now,
        )
    ]
    out = serialize(req)
    assert out["target"] == "V-FILM"
    assert out["status"] == "sent"
    assert len(out["answers"]) == 1
    assert out["answers"][0]["value"] == "PP 90 · EVOH 10"


def test_khc_requests_seed_has_vendor_requests() -> None:
    data = json.loads((ROOT / "seeds" / "khc" / "requests.json").read_text(encoding="utf-8"))
    assert data["tenant"] == "khc-europe"
    vendors = {r["target"]: r for r in data["requests"]}
    assert set(vendors) == {"V-FILM", "V-BOT", "V-GLASS", "V-CAN", "V-WRAP"}
    assert {i["field"] for i in vendors["V-FILM"]["items"]} == {"material_split", "pfas_declaration_ref"}


def test_reminders_and_overdue_when_clock_moves() -> None:
    t0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
    req = DataRequest(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        target_type="vendor",
        target="V-FILM",
        kind="missing_data",
        items=[{"key": "A1|material_split"}],
        due_date=date(2026, 11, 4),
        status="sent",
        sent_at=t0,
    )
    answered = DataRequest(
        id=uuid.uuid4(),
        tenant_id=req.tenant_id,
        target_type="vendor",
        target="V-BOT",
        kind="missing_data",
        items=[{"key": "B1|recycled_content_cert"}],
        due_date=date(2026, 11, 3),
        status="answered",
        sent_at=t0,
    )

    # Day 1: too early for reminder, not overdue yet
    assert check_reminders([req, answered], now=t0 + timedelta(days=1)) == []
    assert req.status == "sent"

    # Day 3 (REMIND_EVERY_DAYS): reminder sent, not overdue yet (due_date == Nov 3)
    notes_d3 = check_reminders([req, answered], now=t0 + timedelta(days=REMIND_EVERY_DAYS))
    assert len(notes_d3) == 1 and notes_d3[0].kind == "reminder" and "V-FILM" in notes_d3[0].text

    # Day 4: past due_date -> marked overdue, but last_reminded_at was Day 3 so no new reminder yet
    assert check_reminders([req, answered], now=t0 + timedelta(days=4)) == []
    assert req.status == "overdue"

    # Day 6 (3 days after Day 3): overdue reminder created
    notes_d6 = check_reminders([req, answered], now=t0 + timedelta(days=6))
    assert len(notes_d6) == 1 and notes_d6[0].kind == "overdue"

    # Once withdrawn, no more reminders
    req.status = "withdrawn"
    assert check_reminders([req], now=t0 + timedelta(days=10)) == []
