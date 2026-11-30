"""Powers: each user type may take only the actions the client agreed (Traces ``access.js`` POWERS). No database."""

from __future__ import annotations

import uuid

import pytest

from app.client.powers import POWERS, access_level, check_save
from app.core.auth import Principal
from app.core.errors import ProblemError
from app.core.permissions import permissions_for
from app.platform.models import TenantRole

# access.js POWERS `who`: Super admin, Admin, Manager, Viewer
AGREED = {
    "sign": [1, 1, 0, 0],
    "approve": [1, 1, 0, 0],
    "submit": [1, 1, 0, 0],
    "writeback": [1, 1, 1, 0],
    "accept": [1, 1, 1, 0],
    "send": [1, 1, 1, 0],
    "model": [1, 1, 0, 0],
    "download": [1, 1, 1, 0],
    "doc-download": [1, 1, 0, 0],
    "sources": [1, 1, 0, 0],
    "connections": [1, 0, 0, 0],
    "add-admins": [1, 0, 0, 0],
}
ROLES = [TenantRole.ORG_ADMIN, TenantRole.ADMIN, TenantRole.ANALYST, TenantRole.VIEWER]
LEVELS = ["Super admin", "Admin", "Manager", "Viewer"]


def _who(role: TenantRole) -> Principal:
    perms = permissions_for(is_platform_admin=False, tenant_role=role, has_tenant=True)
    return Principal(uuid.uuid4(), "x@x.test", "X", False, uuid.uuid4(), perms)


def test_powers_follow_the_agreed_table() -> None:
    assert set(POWERS) == set(AGREED)
    for key, who in AGREED.items():
        permission = POWERS[key][0]
        for role, allowed in zip(ROLES, who, strict=True):
            assert _who(role).has(permission) == bool(allowed), (key, role)


def test_each_role_is_its_traces_user_type() -> None:
    for role, level in zip(ROLES, LEVELS, strict=True):
        assert access_level(_who(role)) == level
    # Monk Spaces consultants work as Admins, and also connect systems
    consultant = _who(TenantRole.CONSULTANT)
    assert access_level(consultant) == "Admin" and consultant.has(POWERS["connections"][0])


DEMO = "khc-demo-state-v3"


def test_a_manager_saves_work_but_cannot_lock_or_issue() -> None:
    manager = _who(TenantRole.ANALYST)
    stored = {"locked": False, "docs": {"A": "ready"}, "gaps": {"G01": "proposed"}, "flags": {"F1": "new"}}
    # accepting an estimate and approving a finding are a Manager's
    check_save(manager, DEMO, stored, {**stored, "gaps": {"G01": "accepted"}, "flags": {"F1": "approved"}})
    with pytest.raises(ProblemError) as lock:
        check_save(manager, DEMO, stored, {**stored, "locked": True})
    assert lock.value.status == 403 and "dataset.approve" in lock.value.extra["permissions"]
    with pytest.raises(ProblemError):
        check_save(manager, DEMO, stored, {**stored, "docs": {"A": "issued"}})
    # an Admin may do both
    check_save(_who(TenantRole.ADMIN), DEMO, stored, {**stored, "locked": True, "docs": {"A": "issued"}})


def test_first_save_with_the_defaults_passes() -> None:
    manager = _who(TenantRole.ANALYST)
    setup = {"company": "Kraft Heinz", "team": [{"id": "AM", "access": "Super admin"}]}
    first = {"locked": False, "docs": {"A": "draft"}, "setup": setup, "scenarios": []}
    check_save(manager, DEMO, None, first, default={"setup": setup})
    with pytest.raises(ProblemError):
        check_save(manager, DEMO, None, {**first, "setup": {**setup, "company": "Other"}}, default={"setup": setup})


def test_only_a_super_admin_changes_admins_on_the_team() -> None:
    team = [{"id": "AM", "access": "Super admin"}, {"id": "OG", "access": "Manager"}]
    stored = {"setup": {"team": team}}
    promoted = {"setup": {"team": [team[0], {"id": "OG", "access": "Admin"}]}}
    with pytest.raises(ProblemError):
        check_save(_who(TenantRole.ADMIN), DEMO, stored, promoted)
    check_save(_who(TenantRole.ORG_ADMIN), DEMO, stored, promoted)
    # an Admin still adds a Manager
    check_save(_who(TenantRole.ADMIN), DEMO, stored, {"setup": {"team": [*team, {"id": "N", "access": "Viewer"}]}})


def test_write_back_and_scenarios() -> None:
    manager = _who(TenantRole.ANALYST)
    queue = [{"id": 1, "status": "accepted", "sys": "Trace One"}]
    check_save(manager, "dp-pages-v2", {"queue": []}, {"queue": queue})
    check_save(manager, "dp-pages-v2", {"queue": queue}, {"queue": [{**queue[0], "status": "sent"}]})
    with pytest.raises(ProblemError):
        check_save(manager, "dp-pages-v2", {}, {"sources": {"DP01": {"by": "vendor"}}})
    with pytest.raises(ProblemError):
        check_save(manager, "kh-scenario-modelling-v7", None, [{"name": "Lighter bottle"}])
    check_save(_who(TenantRole.ADMIN), "kh-scenario-modelling-v7", None, [{"name": "Lighter bottle"}])
