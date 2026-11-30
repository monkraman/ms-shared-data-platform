"""Workspace setup serialization and KHC seed parity (no database needed)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from app.client.setup import serialize_setup
from app.platform.models import LegalEntity, Membership, Tenant, TenantRole, TenantStatus, User

ROOT = Path(__file__).resolve().parent.parent


def test_serialize_setup_from_models() -> None:
    tid = uuid.uuid4()
    uid = uuid.uuid4()
    tenant = Tenant(
        id=tid,
        slug="nordic",
        name="Nordic Foods",
        status=TenantStatus.ACTIVE,
        countries=["DK"],
        modules=["EPR", "PPWR"],
        horizon_lead_months=4,
    )
    tenant.legal_entities = [
        LegalEntity(
            id=uuid.uuid4(),
            tenant_id=tid,
            name="Nordic Foods ApS",
            country="DK",
            registration_number="DK-991",
            producer_role="Importer",
            company_size="Medium",
            reporting_year=2026,
            turnover_gbp=12_500_000.0,
        )
    ]
    user = User(id=uid, email="ana@nordic.example", full_name="Ana")
    mem = Membership(
        id=uuid.uuid4(),
        tenant_id=tid,
        user_id=uid,
        role=TenantRole.ORG_ADMIN,
        title="Compliance Lead",
        owns="Workspace",
        data_owner=["heinz"],
        countries=["DK"],
        focus="country",
        covers=[],
    )
    out = serialize_setup(tenant, [(mem, user)])
    assert out["company"] == "Nordic Foods"
    assert out["markets"] == ["DK"]
    assert out["entities"]["DK"]["role"] == "Importer"
    assert out["entities"]["DK"]["turnover_gbp"] == 12_500_000.0
    assert out["team"][0]["access"] == "Super admin"
    assert out["team"][0]["data_owner"] == ["heinz"]


def test_khc_setup_seed_matches_defaults() -> None:
    data = json.loads((ROOT / "seeds" / "khc" / "setup.json").read_text(encoding="utf-8"))
    assert data["company"] == "Kraft Heinz"
    assert data["markets"] == ["UK", "DK"]
    assert data["entities"]["UK"]["reg"] == "100482"
    assert data["entities"]["DK"]["role"] == "Importer"
    assert len(data["team"]) == 8
