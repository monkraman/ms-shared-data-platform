"""Assessment rules admin (P0-6)."""

from __future__ import annotations

import copy
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.auth import create_platform_token
from app.core.tenancy import tenant_session
from app.modules import assessment, assessment_rules
from app.platform import repository as repo
from app.platform.models import TenantRole, TenantStatus


def _auth(user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_platform_token(user_id, tenant_id)}"}


def test_check_refuses_bad_sections() -> None:
    ram = copy.deepcopy(assessment.shipped_rules()["ram"])
    assert assessment_rules.check("ram", ram) == {}
    assert "data" in assessment_rules.check("ram", {k: v for k, v in ram.items() if k != "red_colours"})
    assert "red_below_main_share" in assessment_rules.check("ram", {**ram, "red_below_main_share": 120})
    grade = copy.deepcopy(assessment.shipped_rules()["ppwr_grade"])
    swapped = {**grade, "thresholds": [["A", 80], ["B", 95], ["C", 70], ["D", 50], ["E", 0]]}
    assert "thresholds" in assessment_rules.check("ppwr_grade", swapped)


@pytest.fixture(scope="module")
def ws(db_client: TestClient) -> dict[str, object]:
    async def build() -> dict[str, object]:
        s = uuid.uuid4().hex[:6]
        async with tenant_session(None, platform_access=True) as db:
            a = await repo.upsert_tenant(db, slug=f"as-a-{s}", name="A", countries=["UK"], status=TenantStatus.ACTIVE)
            oa = await repo.upsert_user(db, email=f"as-oa-{s}@x.test", full_name="Org A")
            pa = await repo.upsert_user(db, email=f"as-pa-{s}@x.test", full_name="Platform", is_platform_admin=True)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            return {"a": a.id, "oa": oa.id, "pa": pa.id}

    return db_client.portal.call(build)


def test_assessment_rules_admin(db_client: TestClient, ws: dict[str, object]) -> None:
    pa_h = _auth(ws["pa"])  # type: ignore[arg-type]
    oa_h = _auth(ws["oa"], ws["a"])  # type: ignore[arg-type]
    assert db_client.get("/api/v1/admin/assessment-rules").status_code == 401
    assert db_client.get("/api/v1/admin/assessment-rules", headers=oa_h).status_code == 403

    got = db_client.get("/api/v1/admin/assessment-rules", headers=pa_h)
    assert got.status_code == 200
    sections = {s["section"]: s["data"] for s in got.json()}
    assert set(sections) == {"ram", "ppwr_grade", "recycled_content"}

    rc = sections["recycled_content"]
    assert (
        db_client.put(
            "/api/v1/admin/assessment-rules/recycled_content", json={**rc, "other": 140}, headers=pa_h
        ).status_code
        == 422
    )
    assert db_client.put("/api/v1/admin/assessment-rules/nope", json=rc, headers=pa_h).status_code == 422
    saved = db_client.put("/api/v1/admin/assessment-rules/recycled_content", json={**rc, "other": 40}, headers=pa_h)
    assert saved.status_code == 200, saved.text
    try:
        assert assessment.rules()["recycled_content"]["other"] == 40
    finally:
        restored = db_client.put("/api/v1/admin/assessment-rules/recycled_content", json=rc, headers=pa_h)
        assert restored.status_code == 200
    assert assessment.rules()["recycled_content"]["other"] == rc["other"]
