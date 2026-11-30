"""Dataset lock snapshot and serialization tests (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.modules import fees
from app.modules.datasets import DatasetVersion, build_snapshot, serialize_dataset
from tests.test_client_view import SEED, _stored

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = fees.registry_from_json(json.loads((ROOT / "seeds" / "regimes" / "regimes.json").read_text("utf-8")))


def test_build_snapshot_and_serialize() -> None:
    products, partners = _stored(json.loads(SEED.read_text("utf-8")))
    snap = build_snapshot(products, partners, ["UK", "DK"], REGISTRY)
    assert snap["markets"] == ["UK", "DK"]
    assert len(snap["catalogue"]["skus"]) == 8
    assert snap["fees"]["totalGBP"] > 0

    row = DatasetVersion(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        version=1,
        period="2026-H2",
        locked=True,
        locked_by=uuid.uuid4(),
        locked_by_name="james.patel@kraftheinz.example",
        locked_at=datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
        snapshot=snap,
    )
    out = serialize_dataset(row)
    assert out["version"] == 1 and out["locked"] is True and out["skus_count"] == 8
    assert serialize_dataset(None) == {"locked": False, "version": None}
