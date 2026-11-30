"""Declarations of Conformity status and serialization tests (no database needed)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.modules.docs import DocRecord, DocShare, serialize_doc, serialize_share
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


def test_serialize_doc_share() -> None:
    s = DocShare(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        doc_id=uuid.uuid4(),
        requested_by=uuid.uuid4(),
        sent_to="retailer@example.com",
        lang="da",
        file_id=uuid.uuid4(),
        sent_at=datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
        note="Requested by buyer",
    )
    out = serialize_share(s)
    assert out["sent_to"] == "retailer@example.com" and out["lang"] == "da"
