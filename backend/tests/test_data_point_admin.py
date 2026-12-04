"""Data points and field catalogue admin CRUD + cache tests (P0-1)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.data_points import _validate_allowed
from app.catalog import catalogue, reference
from app.core.audit import AuditEvent
from app.core.auth import create_platform_token
from app.core.errors import ProblemError
from app.core.tenancy import tenant_session
from app.platform import repository as repo
from app.platform.models import TenantRole, TenantStatus


def _auth(user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_platform_token(user_id, tenant_id)}"}


def test_allowed_range_validation_and_reference_fallback() -> None:
    _validate_allowed("0–100")
    _validate_allowed("1-10")
    _validate_allowed("Yes / No")
    with pytest.raises(ProblemError):
        _validate_allowed("100–10")
    with pytest.raises(ProblemError):
        _validate_allowed("5–5")

    catalogue.reset_cache()
    assert "weight_g" in reference.fields()
    dp = reference.data_point("DP09")
    assert dp is not None and dp["code"] == "DP09"


@pytest.fixture(scope="module")
def ws(db_client: TestClient) -> dict[str, uuid.UUID]:
    async def build() -> dict[str, uuid.UUID]:
        s = uuid.uuid4().hex[:6]
        async with tenant_session(None, platform_access=True) as db:
            a = await repo.upsert_tenant(db, slug=f"dp-a-{s}", name="Client A", status=TenantStatus.ACTIVE)
            oa = await repo.upsert_user(db, email=f"dp-oa-{s}@x.test", full_name="Org A")
            pa = await repo.upsert_user(db, email=f"dp-pa-{s}@x.test", full_name="Platform", is_platform_admin=True)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            return {"a": a.id, "oa": oa.id, "pa": pa.id}

    return db_client.portal.call(build)


def test_permissions_on_admin_datapoints_and_fields(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    oa_h = _auth(ws["oa"], ws["a"])

    # Unauthenticated -> 401
    assert db_client.post("/api/v1/admin/data-points", json={}).status_code == 401
    assert db_client.patch("/api/v1/admin/data-points/DP09", json={}).status_code == 401
    assert db_client.get("/api/v1/admin/fields").status_code == 401
    assert db_client.post("/api/v1/admin/fields", json={}).status_code == 401
    assert db_client.patch("/api/v1/admin/fields/weight_g", json={}).status_code == 401

    # Org admin -> 403
    assert (
        db_client.post(
            "/api/v1/admin/data-points",
            json={"code": "DP99", "name": "Test", "source": "man"},
            headers=oa_h,
        ).status_code
        == 403
    )
    assert db_client.patch("/api/v1/admin/data-points/DP09", json={"name": "X"}, headers=oa_h).status_code == 403
    assert db_client.get("/api/v1/admin/fields", headers=oa_h).status_code == 403
    assert (
        db_client.post(
            "/api/v1/admin/fields",
            json={"key": "test_x", "label": "X", "level": "product", "type": "Text"},
            headers=oa_h,
        ).status_code
        == 403
    )
    assert db_client.patch("/api/v1/admin/fields/weight_g", json={"label": "X"}, headers=oa_h).status_code == 403


def test_data_point_admin_crud_and_audit(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    pa_h = _auth(ws["pa"])

    # Bad country -> 422
    bad = db_client.post(
        "/api/v1/admin/data-points",
        json={"code": "DP901", "name": "Bad country", "source": "man", "countries": ["ZZ"]},
        headers=pa_h,
    )
    assert bad.status_code == 422

    # Create -> 201
    created = db_client.post(
        "/api/v1/admin/data-points",
        json={
            "code": "DP901",
            "name": "Custom test point",
            "description": "Added by admin test",
            "source": "man",
            "outputs": ["rep"],
            "countries": ["UK"],
        },
        headers=pa_h,
    )
    assert created.status_code == 201, created.text
    assert created.json()["active"] is True

    # Duplicate -> 409
    dup = db_client.post(
        "/api/v1/admin/data-points",
        json={"code": "DP901", "name": "Dup", "source": "man"},
        headers=pa_h,
    )
    assert dup.status_code == 409

    # Update & retire -> 200
    patched = db_client.patch(
        "/api/v1/admin/data-points/DP901",
        json={"name": "Custom test point v2", "active": False},
        headers=pa_h,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Custom test point v2"
    assert patched.json()["active"] is False

    async def audit_actions() -> list[str]:
        async with tenant_session(None, platform_access=True) as db:
            rows = (
                await db.scalars(
                    select(AuditEvent).where(AuditEvent.entity_id == "DP901").order_by(AuditEvent.created_at)
                )
            ).all()
            return [r.action for r in rows]

    assert db_client.portal.call(audit_actions) == ["data_point.created", "data_point.updated"]


def test_field_admin_crud_validation_and_retire(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    pa_h = _auth(ws["pa"])
    oa_h = _auth(ws["oa"], ws["a"])

    # Create custom Number field -> 201 and visible in /reference/fields
    created = db_client.post(
        "/api/v1/admin/fields",
        json={
            "key": "custom_score",
            "label": "Custom score",
            "dp": "DP09",
            "level": "product",
            "type": "Number",
            "allowed": "0–100",
        },
        headers=pa_h,
    )
    assert created.status_code == 201, created.text
    assert "custom_score" in db_client.get("/api/v1/reference/fields", headers=oa_h).json()

    # Create a product and PATCH with invalid custom_score -> refused (422)
    sku = f"ADM-{uuid.uuid4().hex[:5].upper()}"
    p_res = db_client.post(
        "/api/v1/products",
        json={
            "sku": sku,
            "name": "Admin test pack",
            "components": [
                {"name": "Bottle", "level": "Primary", "units_per_pack": 1, "material": "Plastic", "weight_g": 20}
            ],
        },
        headers=oa_h,
    )
    assert p_res.status_code == 201, p_res.text

    bad_patch = db_client.patch(
        f"/api/v1/products/{sku}",
        json={"values": {"custom_score": "not-a-number"}},
        headers=oa_h,
    )
    assert bad_patch.status_code == 422

    # Save valid value, then tighten allowed range and check /validation flags it
    ok_patch = db_client.patch(
        f"/api/v1/products/{sku}",
        json={"values": {"custom_score": "80"}},
        headers=oa_h,
    )
    assert ok_patch.status_code == 200

    tighten = db_client.patch(
        "/api/v1/admin/fields/custom_score",
        json={"allowed": "0–50"},
        headers=pa_h,
    )
    assert tighten.status_code == 200
    val_res = db_client.get("/api/v1/validation", headers=oa_h)
    assert val_res.status_code == 200
    assert any(i["field"] == "custom_score" and i["sku"] == sku for i in val_res.json())

    # Retire field -> gone from /reference/fields, still listed in /admin/fields?active=false
    retire = db_client.patch("/api/v1/admin/fields/custom_score", json={"active": False}, headers=pa_h)
    assert retire.status_code == 200
    assert "custom_score" not in db_client.get("/api/v1/reference/fields", headers=oa_h).json()
    inactive = db_client.get("/api/v1/admin/fields?active=false", headers=pa_h).json()
    assert any(f["key"] == "custom_score" for f in inactive)
