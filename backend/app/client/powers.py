"""Powers: actions only some user types may take, checked on the backend.

The Traces frontend lists them in ``access.js`` (POWERS) and, until now, only hid buttons. Its stores are
saved whole (``PUT /client/state/<store>``), so each save is compared with what is stored: a change to a part
that belongs to a power (the dataset lock, a DoC issued, a correction written back, ...) needs that power.
As each action gets its own endpoint, its check moves there; these guards keep the stores safe until then.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.client.areas import store_name
from app.core.auth import Principal
from app.core.errors import ProblemError
from app.core.permissions import Perm

# Traces' power keys (``access.js`` POWERS) and the permission behind each.
POWERS: dict[str, tuple[str, str]] = {
    "sign": (Perm.DOCS_SIGN, "Sign and issue DoCs, send DoCs, publish passports"),
    "approve": (Perm.DATASET_APPROVE, "Lock the dataset and approve the fee"),
    "submit": (Perm.FILINGS_SUBMIT, "Submit filings"),
    "writeback": (Perm.DATA_WRITEBACK, "Sync now and write corrections back to source systems"),
    "accept": (Perm.ESTIMATES_ACCEPT, "Accept estimates, approve or dismiss data pending approval"),
    "send": (Perm.REQUESTS_SEND, "Send vendor forms and data requests"),
    "model": (Perm.SCENARIOS_MODEL, "Build and save scenarios"),
    "download": (Perm.REPORTS_DOWNLOAD, "Download reports and exports (including the RPD file)"),
    "doc-download": (Perm.DOCS_DOWNLOAD, "Download DoCs"),
    "sources": (Perm.SOURCES_APPLY, "Send the data sources form and apply its answers"),
    "connections": (Perm.CONNECTIONS_MANAGE, "Manage connections (Snowflake, Trace One)"),
    "add-admins": (Perm.ADMINS_MANAGE, "Add or remove Admins"),
}


def access_level(principal: Principal) -> str:
    """The Traces user type the principal's permissions amount to."""
    if principal.has(Perm.ADMINS_MANAGE):
        return "Super admin"
    if principal.has(Perm.DOCS_SIGN):
        return "Admin"
    if principal.has(Perm.PRODUCTS_MANAGE):
        return "Manager"
    return "Viewer"


# ── Comparing a save with what is stored ────────────────────────────────────
_MISSING = object()


def _get(data: Any, path: str) -> Any:
    if not path:
        return data
    for part in path.split("."):
        if not isinstance(data, dict) or part not in data:
            return _MISSING
        data = data[part]
    return data


def _empty(v: Any) -> bool:
    return v is _MISSING or v is None or v == {} or v == [] or v is False or v == ""


def changed(old: Any, new: Any) -> bool:
    """Anything different; a part not there before and empty now counts as unchanged."""
    if _empty(old) and _empty(new):
        return False
    return old != new


def becomes(*values: str) -> Callable[[Any, Any], bool]:
    """A status map ({id: status}) where some entry moved to one of ``values``."""

    def check(old: Any, new: Any) -> bool:
        old = old if isinstance(old, dict) else {}
        new = new if isinstance(new, dict) else {}
        return any(v in values and old.get(k) != v for k, v in new.items())

    return check


def leaves_or_becomes(value: str) -> Callable[[Any, Any], bool]:
    """A status map where an entry moved to or away from ``value`` (an issued DoC cannot be un-issued freely)."""

    def check(old: Any, new: Any) -> bool:
        old = old if isinstance(old, dict) else {}
        new = new if isinstance(new, dict) else {}
        return any((old.get(k) == value) != (new.get(k) == value) for k in set(old) | set(new))

    return check


def queue_becomes(*values: str) -> Callable[[Any, Any], bool]:
    """A list of items with ``id`` and ``status`` where an item reached one of ``values``."""

    def check(old: Any, new: Any) -> bool:
        before = {i.get("id"): i.get("status") for i in old if isinstance(i, dict)} if isinstance(old, list) else {}
        items = new if isinstance(new, list) else []
        return any(
            isinstance(i, dict) and i.get("status") in values and before.get(i.get("id")) != i.get("status")
            for i in items
        )

    return check


_ADMIN_ACCESS = {"Super admin", "Admin", "Owner", "Approver", "DoC owner"}


def admins_changed(old: Any, new: Any) -> bool:
    """Setup's team list: someone with Super admin or Admin access added, removed or changed."""

    def admins(team: Any) -> set[tuple[Any, Any]]:
        if not isinstance(team, list):
            return set()
        people = [p for p in team if isinstance(p, dict)]
        return {(p.get("id"), p.get("access")) for p in people if p.get("access") in _ADMIN_ACCESS}

    return admins(old) != admins(new)


@dataclass(frozen=True)
class Guard:
    path: str  # dotted path inside the store; "" is the whole store
    power: str  # key in POWERS, or a plain permission
    what: str  # shown in the refusal
    check: Callable[[Any, Any], bool] = changed


_DEMO = "main"
_DP = "data-points"

GUARDS: dict[str, list[Guard]] = {
    _DEMO: [
        Guard("locked", "approve", "the dataset lock"),
        Guard("majorsAck", "approve", "the fee approval"),
        Guard("docs", "sign", "a Declaration of Conformity issued", leaves_or_becomes("issued")),
        Guard("scenarios", "model", "saved scenarios"),
        Guard("feeMeasures", "model", "modelled packaging changes"),
        Guard("vendorSent", "send", "vendor forms sent"),
        Guard("sources", "connections", "the connections"),
        Guard("setup", Perm.SETTINGS_MANAGE, "the workspace setup"),
        Guard("setup.team", "add-admins", "the Admins on the team", admins_changed),
        Guard("gaps", "accept", "an estimate accepted", becomes("accepted")),
        Guard("gaps", "send", "a data request", becomes("asked", "requested")),
        Guard("flags", "accept", "a finding approved or dismissed", becomes("approved", "rejected")),
        Guard("flags", "send", "a finding sent to the vendor", becomes("vendor")),
        Guard("flags", "writeback", "a correction written back", becomes("sent", "confirmed")),
        Guard("actions", Perm.ACTIONS_MANAGE, "the action tracker"),
        Guard("actionMeta", Perm.ACTIONS_MANAGE, "the action tracker"),
        Guard("planActions", Perm.ACTIONS_MANAGE, "the scenario action plan"),
    ],
    _DP: [
        Guard("used", "accept", "estimates used"),
        Guard("sent", "send", "data requests sent"),
        Guard("csent", "send", "confirmation requests sent"),
        Guard("asked", "send", "data requests sent"),
        Guard("queue", "accept", "a correction accepted", queue_becomes("accepted")),
        Guard("queue", "writeback", "a correction written back", queue_becomes("sent", "returned", "confirmed")),
        Guard("sync", "writeback", "the sync log"),
        Guard("sources", "sources", "the data sources applied"),
        Guard("clientForm.sent", "sources", "the data sources form sent"),
        Guard("clientForm.applied", "sources", "the data sources answers applied"),
    ],
    "scenarios": [Guard("", "model", "saved scenarios")],
    "scenario-assumptions": [Guard("", "model", "scenario assumptions")],
}


def _permission(power: str) -> tuple[str, str]:
    if power in POWERS:
        return POWERS[power]
    return power, power


def check_save(principal: Principal, store: str, old: Any, new: Any, default: Any = None) -> None:
    """Refuse a save that changes a part the principal has no power over.

    ``old`` is what is stored (None if nothing yet). Where nothing is stored yet, ``default`` (the store as
    the frontend starts it, for example with the workspace's setup as seeded) is compared instead, so a
    first save that only carries the defaults passes.
    """
    missing: dict[str, list[str]] = {}
    for g in GUARDS.get(store_name(store), []):
        permission, label = _permission(g.power)
        if principal.has(permission):
            continue
        before = _get(old if old is not None else default, g.path)
        if g.check(before, _get(new, g.path)):
            missing.setdefault(permission, []).append(f"{g.what} ({label.lower()})")
    if missing:
        parts = "; ".join(w for ws in missing.values() for w in ws)
        raise ProblemError(
            403,
            f"You cannot save this: it changes {parts}.",
            extra={"permissions": sorted(missing)},
        )
