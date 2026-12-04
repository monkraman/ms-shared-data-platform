"""Regimes, rate sets and FX admin (P0-4)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.audit import AuditEvent
from app.core.auth import create_platform_token
from app.core.tenancy import tenant_session
from app.modules import registry
from app.platform import repository as repo
from app.platform.models import TenantRole, TenantStatus


def _auth(user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_platform_token(user_id, tenant_id)}"}


@pytest.fixture(scope="module")
def ws(db_client: TestClient) -> dict[str, object]:
    async def build() -> dict[str, object]:
        s = uuid.uuid4().hex[:6]
        async with tenant_session(None, platform_access=True) as db:
            a = await repo.upsert_tenant(
                db, slug=f"rg-a-{s}", name="Client A", countries=["UK"], status=TenantStatus.ACTIVE
            )
            oa = await repo.upsert_user(db, email=f"rg-oa-{s}@x.test", full_name="Org A")
            pa = await repo.upsert_user(db, email=f"rg-pa-{s}@x.test", full_name="Platform", is_platform_admin=True)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            return {"a": a.id, "oa": oa.id, "pa": pa.id, "s": s}

    return db_client.portal.call(build)


def test_regimes_admin_permissions(db_client: TestClient, ws: dict[str, object]) -> None:
    assert db_client.get("/api/v1/admin/regimes").status_code == 401
    oa_h = _auth(ws["oa"], ws["a"])  # type: ignore[arg-type]
    assert db_client.get("/api/v1/admin/regimes", headers=oa_h).status_code == 403
    assert db_client.get("/api/v1/admin/fx-rates", headers=oa_h).status_code == 403
    body = {"on": "2020-01-02", "per_eur": {"EUR": 1}}
    assert db_client.post("/api/v1/admin/fx-rates", json=body, headers=oa_h).status_code == 403


def test_regime_and_rate_sets_lifecycle(db_client: TestClient, ws: dict[str, object]) -> None:
    pa_h = _auth(ws["pa"])  # type: ignore[arg-type]
    rid = f"epr-t{ws['s']}"
    new = {
        "id": rid,
        "name": "EPR Test",
        "country": "ZZ",
        "currency": "EUR",
        "kind": "weight_rate_by_rating",
        "unit": "tonne",
        "rating": "uk",
        "charges": "all",
    }
    assert db_client.post("/api/v1/admin/regimes", json={**new, "kind": "nope"}, headers=pa_h).status_code == 422
    assert db_client.post("/api/v1/admin/regimes", json={**new, "rating": "fr"}, headers=pa_h).status_code == 422
    created = db_client.post("/api/v1/admin/regimes", json=new, headers=pa_h)
    assert created.status_code == 201, created.text
    assert created.json()["rate_sets"] == []
    assert db_client.post("/api/v1/admin/regimes", json=new, headers=pa_h).status_code == 409

    renamed = db_client.patch(f"/api/v1/admin/regimes/{rid}", json={"name": "EPR Test 2"}, headers=pa_h)
    assert renamed.status_code == 200 and renamed.json()["name"] == "EPR Test 2"
    assert db_client.patch("/api/v1/admin/regimes/nope", json={"name": "X"}, headers=pa_h).status_code == 404

    url = f"/api/v1/admin/regimes/{rid}/rate-sets"
    bad = {"valid_from": "2026-01-01", "status": "published", "rates": {"Plastic": {"Purple": 1}}}
    assert db_client.post(url, json=bad, headers=pa_h).status_code == 422
    neg = {"valid_from": "2026-01-01", "status": "published", "rates": {"Plastic": {"": -1}}}
    assert db_client.post(url, json=neg, headers=pa_h).status_code == 422

    first = {"valid_from": "2026-01-01", "status": "illustrative", "rates": {"Plastic": {"Green": 100, "Red": 200}}}
    r1 = db_client.post(url, json=first, headers=pa_h)
    assert r1.status_code == 201, r1.text
    assert r1.json()["rate_sets"][0]["valid_to"] is None

    # Same or earlier start than the latest period -> 409; the first set is untouched.
    assert db_client.post(url, json={**first, "valid_from": "2025-06-01"}, headers=pa_h).status_code == 409

    second = {"valid_from": "2027-01-01", "status": "published", "rates": {"Plastic": {"Green": 110, "Red": 220}}}
    r2 = db_client.post(url, json=second, headers=pa_h)
    assert r2.status_code == 201, r2.text
    sets = r2.json()["rate_sets"]
    assert [s["valid_from"] for s in sets] == ["2026-01-01", "2027-01-01"]
    assert sets[0]["valid_to"] == "2027-01-01" and sets[0]["rates"] == first["rates"]

    async def check() -> None:
        async with tenant_session(None, platform_access=True) as db:
            reg = await registry.load(db)
            regime = next(r for r in reg.regimes if r.id == rid)
            assert regime.rate_set(date(2026, 6, 1)).rate("Plastic", "Red") == 200  # type: ignore[union-attr]
            assert regime.rate_set(date(2027, 6, 1)).rate("Plastic", "Red") == 220  # type: ignore[union-attr]
            actions = (await db.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == rid))).all()
            assert {"regime.created", "regime.updated", "regime.rate_set_added"} <= set(actions)

    db_client.portal.call(check)


def test_fx_rates(db_client: TestClient, ws: dict[str, object]) -> None:
    pa_h = _auth(ws["pa"])  # type: ignore[arg-type]
    listed = db_client.get("/api/v1/admin/regimes", headers=pa_h).json()
    currencies = {r["currency"] for r in listed} | {"EUR"}
    rates = {c: 1.0 if c == "EUR" else 2.0 for c in currencies}

    # An old date, so the rates fee totals use (the newest date) stay as they are for other tests.
    on = "2001-01-0" + str(1 + int(ws["s"], 16) % 9)  # type: ignore[call-overload]
    assert (
        db_client.post("/api/v1/admin/fx-rates", json={"on": on, "per_eur": {"EUR": 2}}, headers=pa_h).status_code
        == 422
    )
    if len(currencies) > 1:
        partial = {"on": on, "per_eur": {"EUR": 1}}
        assert db_client.post("/api/v1/admin/fx-rates", json=partial, headers=pa_h).status_code == 422
    future = {"on": "2999-01-01", "per_eur": rates}
    assert db_client.post("/api/v1/admin/fx-rates", json=future, headers=pa_h).status_code == 422

    saved = db_client.post("/api/v1/admin/fx-rates", json={"on": on, "per_eur": rates, "source": "test"}, headers=pa_h)
    assert saved.status_code == 201, saved.text
    again = db_client.post("/api/v1/admin/fx-rates", json={"on": on, "per_eur": rates, "source": "again"}, headers=pa_h)
    assert again.status_code == 201
    days = db_client.get("/api/v1/admin/fx-rates", headers=pa_h).json()
    mine = [d for d in days if d["on"] == on]
    assert len(mine) == 1 and mine[0]["source"] == "again" and mine[0]["per_eur"]["EUR"] == 1
