"""Validation rules admin CRUD, cache, and dry-run tests (P0-3)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.audit import AuditEvent
from app.core.auth import create_platform_token
from app.core.tenancy import tenant_session
from app.platform import repository as repo
from app.platform.models import TenantRole, TenantStatus
from app.quality import standard
from app.quality.models import ValidationRule


def _auth(user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_platform_token(user_id, tenant_id)}"}


def test_single_rule_dry_run_and_cache_fallback() -> None:
    standard.reset_rules_cache()
    assert any(r["id"] == "V25" for r in standard.rules())

    rule = ValidationRule(
        code="V999",
        dp="",
        name="Test positive weight",
        description="Weight must be > 0",
        kind="range",
        on="component",
        field="weight_g",
        params={"min": 0, "min_exclusive": True},
        scope="All 7 markets",
        severity="error",
        active=True,
    )
    prod = SimpleNamespace(
        sku="SKU-1",
        fields={"product_name": {"value": "Test"}},
        components=[SimpleNamespace(code="C-1", fields={"weight_g": {"value": "-5"}})],
        sales=[SimpleNamespace(fields={"market": {"value": "UK"}, "units_placed": {"value": "100"}})],
    )
    findings = standard.test_single_rule(standard.rule_to_dict(rule), [prod], ["UK"])
    assert len(findings) == 1
    assert findings[0]["rule"] == "V999" and findings[0]["rid"] == "C-1"


@pytest.fixture(scope="module")
def ws(db_client: TestClient) -> dict[str, uuid.UUID]:
    async def build() -> dict[str, uuid.UUID]:
        s = uuid.uuid4().hex[:6]
        async with tenant_session(None, platform_access=True) as db:
            a = await repo.upsert_tenant(
                db, slug=f"vr-a-{s}", name="Client A", countries=["UK"], status=TenantStatus.ACTIVE
            )
            oa = await repo.upsert_user(db, email=f"vr-oa-{s}@x.test", full_name="Org A")
            pa = await repo.upsert_user(db, email=f"vr-pa-{s}@x.test", full_name="Platform", is_platform_admin=True)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            return {"a": a.id, "oa": oa.id, "pa": pa.id}

    return db_client.portal.call(build)


def test_validation_rules_admin_crud_dry_run_and_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    oa_h = _auth(ws["oa"], ws["a"])
    pa_h = _auth(ws["pa"])

    # Unauthenticated -> 401; org admin -> 403
    assert db_client.get("/api/v1/admin/validation-rules").status_code == 401
    assert db_client.get("/api/v1/admin/validation-rules", headers=oa_h).status_code == 403
    assert (
        db_client.post(
            "/api/v1/admin/validation-rules",
            json={"code": "V901", "name": "X", "kind": "is_number", "field": "weight_g"},
            headers=oa_h,
        ).status_code
        == 403
    )

    # Invalid kind -> 422
    assert (
        db_client.post(
            "/api/v1/admin/validation-rules",
            json={"code": "V901", "name": "Bad kind", "kind": "nope", "field": "weight_g"},
            headers=pa_h,
        ).status_code
        == 422
    )

    # Create -> 201; duplicate -> 409
    created = db_client.post(
        "/api/v1/admin/validation-rules",
        json={
            "code": "V901",
            "dp": "DP09",
            "name": "Weight upper bound",
            "kind": "range",
            "on": "component",
            "field": "weight_g",
            "params": {"min": 0, "max": 5000},
        },
        headers=pa_h,
    )
    assert created.status_code == 201, created.text
    assert (
        db_client.post(
            "/api/v1/admin/validation-rules",
            json={"code": "V901", "name": "Dup", "kind": "is_number", "field": "weight_g"},
            headers=pa_h,
        ).status_code
        == 409
    )

    # Dry-run test on workspace A
    dry = db_client.post(
        "/api/v1/admin/validation-rules/V901/test",
        json={"tenant_id": str(ws["a"])},
        headers=pa_h,
    )
    assert dry.status_code == 200 and dry.json()["code"] == "V901"

    # Update & retire
    patched = db_client.patch("/api/v1/admin/validation-rules/V901", json={"active": False}, headers=pa_h)
    assert patched.status_code == 200 and patched.json()["active"] is False

    async def audit_actions() -> list[str]:
        async with tenant_session(None, platform_access=True) as db:
            rows = (
                await db.scalars(
                    select(AuditEvent).where(AuditEvent.entity_id == "V901").order_by(AuditEvent.created_at)
                )
            ).all()
            return [r.action for r in rows]

    assert db_client.portal.call(audit_actions) == ["validation_rule.created", "validation_rule.updated"]
