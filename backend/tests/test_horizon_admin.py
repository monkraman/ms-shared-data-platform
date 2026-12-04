"""Obligations and horizon milestones admin (P0-5)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.auth import create_platform_token
from app.core.tenancy import tenant_session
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
                db, slug=f"hz-a-{s}", name="Client A", countries=["UK"], status=TenantStatus.ACTIVE
            )
            a.modules = ["EPR"]
            oa = await repo.upsert_user(db, email=f"hz-oa-{s}@x.test", full_name="Org A")
            pa = await repo.upsert_user(db, email=f"hz-pa-{s}@x.test", full_name="Platform", is_platform_admin=True)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            return {"a": a.id, "oa": oa.id, "pa": pa.id, "s": s}

    return db_client.portal.call(build)


def test_permissions(db_client: TestClient, ws: dict[str, object]) -> None:
    oa_h = _auth(ws["oa"], ws["a"])  # type: ignore[arg-type]
    for path in ("/api/v1/admin/obligations", "/api/v1/admin/horizon-milestones"):
        assert db_client.get(path).status_code == 401
        assert db_client.get(path, headers=oa_h).status_code == 403


def test_obligations_lifecycle(db_client: TestClient, ws: dict[str, object]) -> None:
    pa_h = _auth(ws["pa"])  # type: ignore[arg-type]
    oid = f"T{ws['s']}"
    body = {"id": oid, "regime": "EPR UK", "kind": "filing", "title": "Test filing", "to_whom": "Regulator"}
    assert db_client.post("/api/v1/admin/obligations", json={**body, "kind": "nope"}, headers=pa_h).status_code == 422
    created = db_client.post("/api/v1/admin/obligations", json=body, headers=pa_h)
    assert created.status_code == 201, created.text
    assert db_client.post("/api/v1/admin/obligations", json=body, headers=pa_h).status_code == 409
    changed = db_client.patch(f"/api/v1/admin/obligations/{oid}", json={"deadline_rule": "1 Oct"}, headers=pa_h)
    assert changed.status_code == 200 and changed.json()["deadline_rule"] == "1 Oct"
    assert db_client.patch("/api/v1/admin/obligations/none", json={"title": "x"}, headers=pa_h).status_code == 404
    assert any(o["id"] == oid for o in db_client.get("/api/v1/admin/obligations", headers=pa_h).json())


def test_milestones_feed_the_horizon_screen(db_client: TestClient, ws: dict[str, object]) -> None:
    pa_h = _auth(ws["pa"])  # type: ignore[arg-type]
    oa_h = _auth(ws["oa"], ws["a"])  # type: ignore[arg-type]
    listed = db_client.get("/api/v1/admin/horizon-milestones", headers=pa_h)
    assert listed.status_code == 200 and listed.json(), "seeded from horizon.json by migration 0032"

    mid = f"test-{ws['s']}"
    base = {"id": mid, "date": "2031-01-01", "title": "Test rule", "module": "EPR", "countries": ["UK"]}
    assert db_client.post("/api/v1/admin/horizon-milestones", json=base, headers=pa_h).status_code == 422
    bad = {**base, "data_points": ["DP999"]}
    assert db_client.post("/api/v1/admin/horizon-milestones", json=bad, headers=pa_h).status_code == 422
    wrong_module = {**base, "module": "XYZ", "data_points": ["DP09"]}
    assert db_client.post("/api/v1/admin/horizon-milestones", json=wrong_module, headers=pa_h).status_code == 422
    created = db_client.post("/api/v1/admin/horizon-milestones", json={**base, "data_points": ["DP09"]}, headers=pa_h)
    assert created.status_code == 201, created.text

    ids = {m["id"] for m in db_client.get("/api/v1/modules/horizon", headers=oa_h).json()["milestones"]}
    assert mid in ids

    off = db_client.patch(f"/api/v1/admin/horizon-milestones/{mid}", json={"active": False}, headers=pa_h)
    assert off.status_code == 200 and off.json()["active"] is False
    ids = {m["id"] for m in db_client.get("/api/v1/modules/horizon", headers=oa_h).json()["milestones"]}
    assert mid not in ids
