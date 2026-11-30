"""Declarations of Conformity status and serialization tests (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.modules.docs import DocRecord, serialize_doc
from tests.test_client_view import SEED, _stored

ROOT = Path(__file__).resolve().parent.parent


def test_serialize_doc_ready_vs_issued() -> None:
    products, _ = _stored(json.loads(SEED.read_text("utf-8")))
    a = next(p for p in products if p.sku == "KHC-SALAD-425")
    a.passport = {}
    out = serialize_doc(a, None)
    assert out["sku"] == "KHC-SALAD-425"
    assert out["status"] in ("draft", "ready")

    rec = DocRecord(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        sku=a.sku,
        status="issued",
        lang="en",
        reference="DOC-KHC-SALAD-425",
        version=1,
        signatory="Maria Lindqvist",
        signed_at=datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
        file_id=uuid.uuid4(),
    )
    issued = serialize_doc(a, rec)
    assert issued["signatory"] == "Maria Lindqvist"
    assert issued["version"] == 1
