"""Traces client API: the generated data matches what the API serves, and records save safely.

The first tests need no database. The rest need PostgreSQL (TEST_DATABASE_URL), like the other DB tests.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.client.areas import AREAS, REFERENCE, SCREEN_TITLES, STATE, reference, screens
from app.core.auth import create_platform_token
from app.core.tenancy import tenant_session
from app.platform import repository as repo
from app.platform.models import TenantRole, TenantStatus

RECORDS = Path(__file__).resolve().parent.parent / "seeds" / "khc" / "records.json"


# ── Generated data (no database) ────────────────────────────────────────────
def test_reference_sections_match_the_api() -> None:
    assert set(reference()) == set(REFERENCE)
    ref = reference()
    assert {"MATERIALS", "YEAR2", "DK_BASE", "RATE_TABLE", "FEE_YEARS"} <= ref["fees"].keys()
    assert ref["rules"]["dpValidation"][0]["id"].startswith("V")
    assert {"UK", "DK"} <= ref["data_points"]["dpMap"].keys()
    assert ref["materials"]["switches"]["body"]["Plastic"]


def test_khc_records_cover_every_area() -> None:
    fixture = json.loads(RECORDS.read_text(encoding="utf-8"))
    assert fixture["tenant"] == "khc-europe"
    assert set(fixture["records"]) == set(AREAS)
    issues = fixture["records"]["issues"]
    assert len(issues["gaps"]) == 14 and issues["gaps"][0]["id"] == "G01"
    assert fixture["records"]["compliance"]["obligations"]


def test_every_screen_names_only_what_the_api_serves() -> None:
    assert set(screens()) == set(SCREEN_TITLES)
    for sid, need in screens().items():
        assert set(need["reference"]) <= set(REFERENCE), sid
        assert set(need["records"]) <= set(AREAS), sid
        assert set(need["state"]) <= set(STATE), sid
    assert screens()["home"]["catalogue"] is True
    assert "issues" in screens()["data-gaps"]["records"]


def test_swagger_lists_one_route_per_screen(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]
    for sid in screens():
        assert f"/api/v1/client/screens/{sid}" in paths
    assert "put" in paths["/api/v1/client/records/{area}"]
    assert "put" in paths["/api/v1/client/state/{store}"]


# ── Saving records (PostgreSQL) ─────────────────────────────────────────────
def _auth(user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_platform_token(user_id, tenant_id)}"}


@pytest.fixture(scope="module")
def ws(db_client: TestClient) -> dict[str, uuid.UUID]:
    async def build() -> dict[str, uuid.UUID]:
        s = uuid.uuid4().hex[:6]
        async with tenant_session(None, platform_access=True) as db:
            a = await repo.upsert_tenant(
                db, slug=f"cl-a-{s}", name="A", status=TenantStatus.ACTIVE, countries=["UK", "DK"]
            )
            b = await repo.upsert_tenant(
                db, slug=f"cl-b-{s}", name="B", status=TenantStatus.ACTIVE, countries=["UK", "DK"]
            )
            oa = await repo.upsert_user(db, email=f"cl-oa-{s}@x.test", full_name="Org A")
            an = await repo.upsert_user(db, email=f"cl-an-{s}@x.test", full_name="Analyst A")
            viewer = await repo.upsert_user(db, email=f"cl-v-{s}@x.test", full_name="Viewer A")
            ob = await repo.upsert_user(db, email=f"cl-ob-{s}@x.test", full_name="Org B")
            ad = await repo.upsert_user(db, email=f"cl-ad-{s}@x.test", full_name="Admin A")
            await repo.ensure_membership(db, tenant_id=a.id, user_id=ad.id, role=TenantRole.ADMIN)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=oa.id, role=TenantRole.ORG_ADMIN)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=an.id, role=TenantRole.ANALYST)
            await repo.ensure_membership(db, tenant_id=a.id, user_id=viewer.id, role=TenantRole.VIEWER)
            await repo.ensure_membership(db, tenant_id=b.id, user_id=ob.id, role=TenantRole.ORG_ADMIN)
            ids = {"a": a.id, "b": b.id, "oa": oa.id, "an": an.id, "viewer": viewer.id, "ob": ob.id, "ad": ad.id}
            # Longer names the later tests use for the same people.
            return {**ids, "analyst": an.id, "admin": ad.id, "org_admin": oa.id, "other": ob.id}

    return db_client.portal.call(build)


def test_empty_workspace_has_nothing_stored(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    res = db_client.get("/api/v1/client/records/issues", headers=_auth(ws["oa"], ws["a"]))
    assert res.status_code == 200, res.text
    assert res.json() == {"stored": False, "version": None, "updated_at": None, "data": None}


def test_save_read_and_version_conflict(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    h = _auth(ws["oa"], ws["a"])
    gaps = {"gaps": [{"id": "G01", "what": "Total pack weight"}], "flags": []}
    first = db_client.put("/api/v1/client/records/issues", json={"data": gaps}, headers=h)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1 and first.json()["stored"] is True

    again = db_client.put("/api/v1/client/records/issues", json={"data": gaps, "version": 1}, headers=h)
    assert again.json()["version"] == 2
    stale = db_client.put("/api/v1/client/records/issues", json={"data": {}, "version": 1}, headers=h)
    assert stale.status_code == 409
    assert db_client.get("/api/v1/client/records/issues", headers=h).json()["data"] == gaps


def test_writes_need_the_area_permission(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    body = {"data": {"setupDefaults": {}}}
    # an analyst saves stores and data, but not the workspace's setup; a viewer saves nothing
    assert db_client.put("/api/v1/client/records/setup", json=body, headers=_auth(ws["an"], ws["a"])).status_code == 403
    store = {"data": {"markets": ["UK"]}}
    assert (
        db_client.put(
            "/api/v1/client/state/khc-demo-state-v3", json=store, headers=_auth(ws["an"], ws["a"])
        ).status_code
        == 200
    )
    viewer = _auth(ws["viewer"], ws["a"])
    assert db_client.put("/api/v1/client/state/khc-demo-state-v3", json=store, headers=viewer).status_code == 403
    assert db_client.get("/api/v1/client/state/khc-demo-state-v3", headers=viewer).json()["data"] == store["data"]
    # the store's name and its first (browser) name are the same store
    assert db_client.get("/api/v1/client/state/main", headers=viewer).json()["data"] == store["data"]


def test_records_stay_in_their_workspace(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    db_client.put(
        "/api/v1/client/records/compliance", json={"data": {"obligations": [1]}}, headers=_auth(ws["oa"], ws["a"])
    )
    other = db_client.get("/api/v1/client/records/compliance", headers=_auth(ws["ob"], ws["b"]))
    assert other.json()["stored"] is False


def test_screen_returns_everything_it_reads(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    res = db_client.get("/api/v1/client/screens/data-gaps", headers=_auth(ws["oa"], ws["a"]))
    assert res.status_code == 200, res.text
    body = res.json()
    need = screens()["data-gaps"]
    assert set(body["reference"]) == set(need["reference"])
    assert set(body["records"]) == set(need["records"])
    assert body["records"]["issues"]["stored"] is True
    assert body["catalogue"]["skus"] == []
    assert set(body["state"]) == set(need["state"]) and "main" in body["state"]
    assert db_client.get("/api/v1/client/screens/data-gaps").status_code == 401


def test_access_names_the_user_type_and_powers(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    manager = db_client.get("/api/v1/client/access", headers=_auth(ws["an"], ws["a"])).json()
    assert manager["access_level"] == "Manager"
    assert manager["powers"]["writeback"] is True and manager["powers"]["approve"] is False
    admin = db_client.get("/api/v1/client/access", headers=_auth(ws["ad"], ws["a"])).json()
    assert admin["access_level"] == "Admin" and admin["powers"]["sign"] and not admin["powers"]["add-admins"]
    assert db_client.get("/api/v1/client/access", headers=_auth(ws["viewer"], ws["a"])).json()["access_level"] == (
        "Viewer"
    )


def test_store_save_needs_the_power(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    store = "/api/v1/client/state/main"
    manager, admin = _auth(ws["an"], ws["a"]), _auth(ws["ad"], ws["a"])
    current = db_client.get(store, headers=manager).json()
    base = {**(current["data"] or {}), "locked": False}
    saved = db_client.put(store, json={"data": base}, headers=manager)
    assert saved.status_code == 200, saved.text
    refused = db_client.put(store, json={"data": {**base, "locked": True}}, headers=manager)
    assert refused.status_code == 403 and "dataset.approve" in refused.json()["permissions"]
    assert db_client.put(store, json={"data": {**base, "locked": True}}, headers=admin).status_code == 200


def test_only_org_admins_manage_admins(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    admin, org = _auth(ws["ad"], ws["a"]), _auth(ws["oa"], ws["a"])
    s = uuid.uuid4().hex[:6]
    new_admin = {"email": f"cl-na-{s}@x.test", "full_name": "New admin", "role": "admin"}
    assert db_client.post("/api/v1/team", json=new_admin, headers=admin).status_code == 403
    assert db_client.patch(f"/api/v1/team/{ws['oa']}", json={"role": "viewer"}, headers=admin).status_code == 403
    reset = {"password": "Temporary-Pass-2026"}
    assert db_client.post(f"/api/v1/team/{ws['oa']}/password", json=reset, headers=admin).status_code == 403
    manager = {"email": f"cl-nm-{s}@x.test", "full_name": "New manager", "role": "analyst"}
    assert db_client.post("/api/v1/team", json=manager, headers=admin).status_code == 201
    assert db_client.post("/api/v1/team", json=new_admin, headers=org).status_code == 201


def test_fees_ratings_and_regimes(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    from app.modules import registry

    seed_file = Path(__file__).resolve().parent.parent / "seeds" / "regimes" / "regimes.json"
    data = json.loads(seed_file.read_text("utf-8"))

    async def seed() -> None:
        async with tenant_session(None, platform_access=True) as db:
            await registry.store(db, data)

    db_client.portal.call(seed)
    h = _auth(ws["viewer"], ws["a"])
    regimes = db_client.get("/api/v1/client/regimes", headers=h)
    assert regimes.status_code == 200, regimes.text
    assert {r["id"] for r in regimes.json()["regimes"]} >= {"epr-uk", "epr-dk"}
    got = db_client.get("/api/v1/client/fees", headers=h).json()
    assert got["lines"] == [] and {m["key"] for m in got["markets"]} == {"uk", "dk"}
    scenario = db_client.post("/api/v1/client/fees", json={"growth": {"A": 10}}, headers=h)
    assert scenario.status_code == 200, scenario.text
    assert db_client.get("/api/v1/client/ratings", headers=h).json()["components"] == {}


def test_issues_and_standard(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    h = _auth(ws["viewer"], ws["a"])
    got = db_client.get("/api/v1/client/issues", headers=h)
    assert got.status_code == 200, got.text
    assert set(got.json()) >= {"UK", "DK"} and got.json()["UK"]["findings"] == []
    rules = db_client.get("/api/v1/client/standard", headers=h).json()
    assert any(r["id"] == "V14" and r["run"] for r in rules)


def test_issue_actions_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    for path in ("accept", "request", "approve", "dismiss"):
        r = db_client.post(f"/api/v1/client/issues/A1|weight_g/{path}", headers=viewer_h)
        assert r.status_code == 403, (path, r.status_code)
    r = db_client.post("/api/v1/client/issues/A1|weight_g/value", json={"value": "25"}, headers=viewer_h)
    assert r.status_code == 403


def test_requests_lifecycle_and_isolation(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    payload = {
        "target_type": "vendor",
        "target": "V-FILM",
        "kind": "missing_data",
        "items": [{"key": "A1|material_split", "rid": "A1", "field": "material_split"}],
    }
    assert db_client.post("/api/v1/client/requests", json=payload, headers=viewer_h).status_code == 403
    created = db_client.post("/api/v1/client/requests", json=payload, headers=analyst_h)
    assert created.status_code == 201, created.text
    rid = created.json()["id"]
    assert created.json()["status"] == "sent"

    assert any(r["id"] == rid for r in db_client.get("/api/v1/client/requests", headers=viewer_h).json())
    assert db_client.get("/api/v1/client/requests", headers=other_h).json() == []
    assert db_client.post(f"/api/v1/client/requests/{rid}/withdraw", headers=other_h).status_code == 404
    assert db_client.post(f"/api/v1/client/requests/{rid}/withdraw", headers=viewer_h).status_code == 403

    withdrawn = db_client.post(f"/api/v1/client/requests/{rid}/withdraw", headers=analyst_h)
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "withdrawn"


def test_notifications_and_read_isolation(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    from app.quality.notifications import Notification

    async def seed_note() -> uuid.UUID:
        async with tenant_session(ws["a"]) as db:
            n = Notification(tenant_id=ws["a"], user_id=ws["viewer"], kind="reminder", text="Check V-FILM")
            db.add(n)
            await db.flush()
            return n.id

    nid = db_client.portal.call(seed_note)
    viewer_h = _auth(ws["viewer"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    notes = db_client.get("/api/v1/client/notifications", headers=viewer_h).json()
    assert any(n["id"] == str(nid) and n["read_at"] is None for n in notes)
    assert db_client.get("/api/v1/client/notifications", headers=other_h).json() == []
    assert db_client.post(f"/api/v1/client/notifications/{nid}/read", headers=other_h).status_code == 404
    read = db_client.post(f"/api/v1/client/notifications/{nid}/read", headers=viewer_h)
    assert read.status_code == 200 and read.json()["read_at"] is not None


def test_setup_endpoints_and_admin_guard(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    admin_h = _auth(ws["admin"], ws["a"])
    org_h = _auth(ws["org_admin"], ws["a"])

    got = db_client.get("/api/v1/client/setup", headers=viewer_h)
    assert got.status_code == 200 and got.json()["company"]
    assert db_client.put("/api/v1/client/setup", json={"company": "X"}, headers=viewer_h).status_code == 403

    # Admin without admins.manage cannot promote a viewer to admin
    r = db_client.put(
        "/api/v1/client/setup",
        json={"team": [{"id": str(ws["viewer"]), "access": "Admin"}]},
        headers=admin_h,
    )
    assert r.status_code == 403

    # Org admin can update legal entity & markets
    ok = db_client.put(
        "/api/v1/client/setup",
        json={
            "entities": {"UK": {"name": "Workspace A UK Ltd", "role": "Brand owner", "reg": "100482", "size": "Large"}}
        },
        headers=org_h,
    )
    assert ok.status_code == 200 and ok.json()["entities"]["UK"]["reg"] == "100482"


def test_obligations_calendar_and_reminders_isolation(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    obs = db_client.get("/api/v1/client/obligations", headers=viewer_h)
    assert obs.status_code == 200 and "obligations" in obs.json()

    rem = db_client.post(
        "/api/v1/client/reminders",
        json={"date": "2026-12-01", "title": "Board sign-off", "note": "Bring UK fee"},
        headers=viewer_h,
    )
    assert rem.status_code == 201
    rid = rem.json()["id"]

    ics = db_client.get("/api/v1/client/calendar.ics", headers=viewer_h)
    assert ics.status_code == 200 and "Board sign-off" in ics.text
    assert db_client.get("/api/v1/client/obligations", headers=other_h).json()["reminders"] == []
    assert db_client.delete(f"/api/v1/client/reminders/{rid}", headers=other_h).status_code == 404
    assert db_client.delete(f"/api/v1/client/reminders/{rid}", headers=viewer_h).status_code == 204


def test_files_upload_evidence_and_isolation(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    import base64

    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])
    payload = {
        "name": "spec-sheet.pdf",
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(b"%PDF-1.4\ntest").decode(),
        "category": "evidence",
        "linked_type": "component",
        "linked_id": "A1",
    }
    assert db_client.post("/api/v1/client/files", json=payload, headers=viewer_h).status_code == 403
    up = db_client.post("/api/v1/client/files", json=payload, headers=analyst_h)
    assert up.status_code == 201, up.text
    fid = up.json()["id"]
    assert db_client.get(f"/api/v1/client/files/{fid}", headers=viewer_h).status_code == 200
    assert any(f["id"] == fid for f in db_client.get("/api/v1/client/evidence", headers=viewer_h).json())
    assert db_client.get(f"/api/v1/client/files/{fid}", headers=other_h).status_code == 404
    assert db_client.get("/api/v1/client/evidence", headers=other_h).json() == []


def test_dataset_lock_unlock_and_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    admin_h = _auth(ws["admin"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    assert db_client.get("/api/v1/client/dataset", headers=viewer_h).json()["locked"] is False
    assert (
        db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-H2"}, headers=viewer_h).status_code == 403
    )
    assert (
        db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-H2"}, headers=analyst_h).status_code == 403
    )

    locked = db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-H2"}, headers=admin_h)
    assert locked.status_code == 201 and locked.json()["version"] == 1 and locked.json()["locked"] is True
    assert db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-H2"}, headers=admin_h).status_code == 409
    assert db_client.get("/api/v1/client/dataset", headers=other_h).json()["locked"] is False

    unlocked = db_client.post("/api/v1/client/dataset/unlock", headers=admin_h)
    assert unlocked.status_code == 200 and unlocked.json()["locked"] is False


def test_uk_rpd_requires_lock_and_stores_export(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    analyst_h = _auth(ws["analyst"], ws["a"])
    admin_h = _auth(ws["admin"], ws["a"])

    # Requires locked dataset first
    assert db_client.get("/api/v1/client/reports/uk-rpd", headers=analyst_h).status_code == 409
    assert db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-H2"}, headers=admin_h).status_code == 201
    # Empty workspace -> 0 rows -> ok CSV stored in /client/reports
    r = db_client.get("/api/v1/client/reports/uk-rpd", headers=analyst_h)
    assert r.status_code == 200 and r.text.startswith("organisation_id,")
    assert len(db_client.get("/api/v1/client/reports", headers=analyst_h).json()) >= 1


def test_dk_report_and_filings_submit_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    from app.modules.filings import Filing

    async def seed_filing() -> uuid.UUID:
        async with tenant_session(ws["a"]) as db:
            f = Filing(tenant_id=ws["a"], period="2026-Q3", title="Q3 report", status="draft")
            db.add(f)
            await db.flush()
            return f.id

    fid = db_client.portal.call(seed_filing)
    analyst_h = _auth(ws["analyst"], ws["a"])
    admin_h = _auth(ws["admin"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    # The UK RPD test above leaves workspace A locked; start this one unlocked.
    db_client.post("/api/v1/client/dataset/unlock", headers=admin_h)
    assert db_client.get("/api/v1/client/reports/dk-report", headers=analyst_h).status_code == 409
    assert db_client.post("/api/v1/client/dataset/lock", json={"period": "2026-Q3"}, headers=admin_h).status_code == 201
    dk = db_client.get("/api/v1/client/reports/dk-report", headers=analyst_h)
    assert dk.status_code == 200 and dk.text.startswith("sku,product_name,")

    assert db_client.post(f"/api/v1/client/filings/{fid}/submit", headers=analyst_h).status_code == 403
    assert db_client.post(f"/api/v1/client/filings/{fid}/submit", headers=other_h).status_code == 404
    sub = db_client.post(
        f"/api/v1/client/filings/{fid}/submit",
        json={"receipt": "VANA-Q3-2026-1"},
        headers=admin_h,
    )
    assert sub.status_code == 200 and sub.json()["status"] == "submitted" and sub.json()["receipt"] == "VANA-Q3-2026-1"


def test_docs_list_and_sign_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    assert db_client.get("/api/v1/client/docs", headers=viewer_h).status_code == 200
    assert db_client.post("/api/v1/client/docs/SKU-1/sign", headers=viewer_h).status_code == 403
    assert db_client.post("/api/v1/client/docs/SKU-1/sign", headers=analyst_h).status_code == 403


def test_doc_shares_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    assert db_client.get("/api/v1/client/docs/shares", headers=viewer_h).status_code == 200
    assert (
        db_client.post(
            f"/api/v1/client/docs/{uuid.uuid4()}/share",
            json={"sent_to": "buyer@example.com"},
            headers=analyst_h,
        ).status_code
        == 403
    )


def test_writeback_list_export_and_snowflake_guard(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    assert db_client.get("/api/v1/client/writeback", headers=viewer_h).status_code == 200
    assert db_client.post("/api/v1/client/writeback/sap/export", headers=viewer_h).status_code == 403
    assert db_client.post("/api/v1/client/writeback/snowflake/export", headers=analyst_h).status_code == 422
    r = db_client.post("/api/v1/client/writeback/sap/export", headers=analyst_h)
    assert r.status_code == 200 and r.text.startswith("material_number,")


def test_client_actions_flow_and_permissions(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    assert db_client.get("/api/v1/client/actions", headers=viewer_h).status_code == 200
    assert db_client.post("/api/v1/client/actions", json={"title": "Test action"}, headers=viewer_h).status_code == 403

    created = db_client.post(
        "/api/v1/client/actions",
        json={"title": "Switch cap material", "assignee_id": "OG", "due": "2027-04-01"},
        headers=analyst_h,
    )
    assert created.status_code == 201
    aid = created.json()["id"]

    stepped = db_client.post(f"/api/v1/client/actions/{aid}/step", json={"status": "Accepted"}, headers=analyst_h)
    assert stepped.status_code == 200 and stepped.json()["status"] == "Accepted"

    nudged = db_client.post(f"/api/v1/client/actions/{aid}/nudge", json={"to": "Oliver Grant"}, headers=analyst_h)
    assert nudged.status_code == 200 and len(nudged.json()["nudges"]) == 1

    shelved = db_client.post(f"/api/v1/client/actions/{aid}/shelve", json={"shelved": True}, headers=analyst_h)
    assert shelved.status_code == 200 and shelved.json()["shelved"] is not None

    # Tenant isolation: another workspace cannot see or touch this action.
    assert all(a["id"] != aid for a in db_client.get("/api/v1/client/actions", headers=other_h).json())
    assert (
        db_client.post(f"/api/v1/client/actions/{aid}/step", json={"status": "Verified"}, headers=other_h).status_code
        == 404
    )


def test_scenarios_and_hotspots(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    # Saving a scenario is an Admin power (scenarios.model); a Manager (analyst) may not.
    admin_h = _auth(ws["admin"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    assert db_client.get("/api/v1/client/scenarios", headers=viewer_h).status_code == 200
    assert db_client.post("/api/v1/client/scenarios", json={"name": "Try PET"}, headers=viewer_h).status_code == 403

    created = db_client.post(
        "/api/v1/client/scenarios",
        json={"name": "Mono-PP bottle", "changes": {"A1": {"weight": 22.0}}, "growth": {"A": 5}},
        headers=admin_h,
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    # Tenant isolation: another workspace cannot see or delete this scenario.
    assert all(s["id"] != sid for s in db_client.get("/api/v1/client/scenarios", headers=other_h).json())
    assert db_client.delete(f"/api/v1/client/scenarios/{sid}", headers=other_h).status_code == 404
    assert db_client.delete(f"/api/v1/client/scenarios/{sid}", headers=admin_h).status_code == 204
    assert db_client.get("/api/v1/client/hotspots", headers=viewer_h).status_code == 200


def test_change_log_and_export(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    analyst_h = _auth(ws["analyst"], ws["a"])
    other_h = _auth(ws["other"], ws["b"])

    # Trigger an audited change in workspace A
    db_client.post("/api/v1/client/actions", json={"title": "Audited action"}, headers=analyst_h)
    entries = db_client.get("/api/v1/client/change-log", headers=viewer_h).json()
    assert any(e["action"] == "action.created" for e in entries)

    # Viewer cannot export CSV (requires reports.download); analyst can
    assert db_client.get("/api/v1/client/change-log/export", headers=viewer_h).status_code == 403
    csv_resp = db_client.get("/api/v1/client/change-log/export", headers=analyst_h)
    assert csv_resp.status_code == 200 and csv_resp.text.startswith("at,who,kind,action,page,detail")

    # Tenant isolation: workspace B does not see workspace A's events
    other_entries = db_client.get("/api/v1/client/change-log", headers=other_h).json()
    assert all(e["action"] != "action.created" for e in other_entries)


def test_horizon_and_risk(db_client: TestClient, ws: dict[str, uuid.UUID]) -> None:
    viewer_h = _auth(ws["viewer"], ws["a"])
    h = db_client.get("/api/v1/client/horizon", headers=viewer_h)
    assert h.status_code == 200 and "requirements" in h.json() and "lead_classes" in h.json()
    r = db_client.get("/api/v1/client/risk", headers=viewer_h)
    assert r.status_code == 200 and "groups" in r.json() and "rows" in r.json()
