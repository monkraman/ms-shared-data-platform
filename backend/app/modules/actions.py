"""Action tracker service: steps history, assignee, nudges and shelving."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from app.core.errors import ProblemError
from app.modules.models import ActionItem

ACTION_STEPS = ("Proposed", "Accepted", "In trial", "Verified")


def _today() -> date:
    return datetime.now(UTC).date()


def _parse_date(val: str | date | None) -> date | None:
    if val is None or isinstance(val, date):
        return val
    return date.fromisoformat(val)


def action_out(item: ActionItem) -> dict[str, Any]:
    """Serialize an ActionItem into the Traces action tracker shape."""
    assigned = (
        {"by": item.assigned_by, "on": item.assigned_on.isoformat()} if item.assigned_by and item.assigned_on else None
    )
    shelved = (
        {"by": item.shelved_by, "on": item.shelved_on.isoformat()} if item.shelved_by and item.shelved_on else None
    )
    return {
        "id": str(item.id),
        "recommendation_id": item.recommendation_id,
        "title": item.title,
        "detail": item.detail,
        "kind": item.kind,
        "regime": item.regime,
        "sku": item.sku,
        "status": item.status,
        "owner": item.owner,
        "assignee_id": item.assignee_id,
        "due": item.due_date.isoformat() if item.due_date else None,
        "updated": item.updated_on.isoformat() if item.updated_on else None,
        "assigned": assigned,
        "history": list(item.history or []),
        "nudges": list(item.nudges or []),
        "shelved": shelved,
        "impact_value": item.impact_value,
        "impact_label": item.impact_label,
        "currency": item.currency,
    }


def move_step(item: ActionItem, *, status: str, actor: str, on: date | None = None) -> dict[str, Any]:
    """Move an action to a new tracker step and append to its step history."""
    if status not in ACTION_STEPS:
        raise ProblemError(
            422,
            f"Status must be one of {', '.join(ACTION_STEPS)}.",
            title="Invalid action step",
        )
    when = on or _today()
    before = {"status": item.status}
    item.status = status
    item.updated_on = when
    item.history = [*(item.history or []), {"st": status, "who": actor, "on": when.isoformat()}]
    return {"before": before, "after": {"status": status, "updated": when.isoformat()}}


def add_nudge(item: ActionItem, *, by: str, to: str, on: date | None = None) -> dict[str, str]:
    """Record a nudge on an action item."""
    if not to.strip():
        raise ProblemError(422, "Recipient 'to' is required for a nudge.", title="Missing recipient")
    when = on or _today()
    entry = {"by": by, "to": to.strip(), "on": when.isoformat()}
    item.nudges = [*(item.nudges or []), entry]
    item.updated_on = when
    return entry


def set_shelved(item: ActionItem, *, shelved: bool, actor: str, on: date | None = None) -> dict[str, Any]:
    """Shelve or unshelve an action item."""
    when = on or _today()
    before = {"shelved_by": item.shelved_by, "shelved_on": item.shelved_on.isoformat() if item.shelved_on else None}
    if shelved:
        item.shelved_by = actor
        item.shelved_on = when
    else:
        item.shelved_by = None
        item.shelved_on = None
    item.updated_on = when
    return {
        "before": before,
        "after": {
            "shelved_by": item.shelved_by,
            "shelved_on": item.shelved_on.isoformat() if item.shelved_on else None,
        },
    }


def apply_seed_record(item: ActionItem, rec: dict[str, Any], rec_meta: dict[str, Any] | None = None) -> None:
    """Populate an ActionItem from a Traces startActions entry."""
    meta = rec_meta or {}
    item.recommendation_id = rec["id"]
    item.title = meta.get("title") or f"Recommendation {rec['id']}"
    item.detail = meta.get("detail") or ""
    item.kind = meta.get("type") or "recommendation"
    item.sku = meta.get("sku")
    item.status = rec.get("status", "Proposed")
    item.assignee_id = rec.get("owner")
    item.owner = rec.get("owner") or ""
    item.due_date = _parse_date(rec.get("due"))
    item.updated_on = _parse_date(rec.get("updated"))
    assigned = rec.get("assigned") or {}
    item.assigned_by = assigned.get("by")
    item.assigned_on = _parse_date(assigned.get("on"))
    item.history = list(rec.get("history") or [])
    item.nudges = list(rec.get("nudges") or [])
