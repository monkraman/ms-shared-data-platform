"""Denmark report CSV, filings serialization and KHC seed parity (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from app.modules.datasets import build_snapshot
from app.modules.filings import Filing, serialize_filing
from app.modules.reports import dk_report
from tests.test_client_view import SEED, _stored
from tests.test_datasets import REGISTRY

ROOT = Path(__file__).resolve().parent.parent


def test_dk_report_csv_from_snapshot() -> None:
    products, partners = _stored(json.loads(SEED.read_text("utf-8")))
    snap = build_snapshot(products, partners, ["UK", "DK"], REGISTRY)
    csv_text, count = dk_report.to_csv(snap)
    assert count == 21
    assert csv_text.startswith("sku,product_name,component_id,")
    assert "A1" in csv_text


def test_serialize_filing_and_khc_seed() -> None:
    f = Filing(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        obligation_id="O10",
        period="2025-H2",
        title="2025-H2 packaging data to RPD",
        due_date=date(2026, 4, 1),
        submitted_by_name="Anna Morgan",
        submitted_at=datetime(2026, 3, 31, 10, 0, tzinfo=UTC),
        receipt="RPD-2025-H2-388104",
        status="submitted",
    )
    out = serialize_filing(f)
    assert out["receipt"] == "RPD-2025-H2-388104" and out["status"] == "submitted"

    seed_data = json.loads((ROOT / "seeds" / "khc" / "filings.json").read_text("utf-8"))
    assert len(seed_data["filings"]) == 7
    assert {x["obligation_id"] for x in seed_data["filings"]} == {"O7", "O9", "O10", "O11", "O14", "O17", "O18"}
