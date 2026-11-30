"""Data requests serialization and KHC seed parity (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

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
