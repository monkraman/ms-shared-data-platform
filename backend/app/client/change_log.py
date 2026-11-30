"""Change log: maps ``audit_events`` into the Traces ``activity.js`` shape and CSV export."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.core.audit import AuditEvent

KINDS = (
    "Signed",
    "Approved",
    "Sent",
    "Downloaded",
    "Uploaded",
    "Changed",
    "Removed",
    "Synced",
    "Signed in",
    "Signed out",
)


def kind_of(action: str) -> str:
    """Map a backend ``AuditEvent.action`` to one of Traces' ``KINDS``."""
    a = (action or "").lower()
    if "sign_in" in a or a == "auth.login":
        return "Signed in"
    if "sign_out" in a or a == "auth.logout":
        return "Signed out"
    if a.endswith(".signed") or a == "doc.signed":
        return "Signed"
    if any(k in a for k in ("approve", "accept", "lock", "submit", "confirm")) and "unlock" not in a:
        return "Approved"
    if any(k in a for k in ("sent", "send", "share", "request", "nudge")):
        return "Sent"
    if any(k in a for k in ("export", "download", "report.")):
        return "Downloaded"
    if any(k in a for k in ("upload", "import")):
        return "Uploaded"
    if any(k in a for k in ("delete", "remove", "withdraw", "unlock", "dismiss", "shelve")):
        return "Removed"
    if "sync" in a:
        return "Synced"
    return "Changed"


def _initials(email_or_name: str) -> str:
    local = email_or_name.split("@", 1)[0]
    parts = [p for p in local.replace(".", " ").replace("_", " ").split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return local[:2].upper() or "?"


def _diff_changes(
    entity_type: str,
    entity_id: str | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> list[dict[str, str]]:
    area = entity_type.replace("_", " ").title()
    item = entity_id or ""
    b = before or {}
    a = after or {}
    keys = list(dict.fromkeys([*b.keys(), *a.keys()]))
    changes: list[dict[str, str]] = []
    for k in keys:
        bv = b.get(k)
        av = a.get(k)
        if bv != av:
            changes.append(
                {
                    "area": f"{area} · {k}",
                    "item": item,
                    "from": "" if bv is None else str(bv),
                    "to": "" if av is None else str(av),
                }
            )
    return changes


def serialize_event(event: AuditEvent) -> dict[str, Any]:
    """Serialize an ``AuditEvent`` into Traces' ``activity.js`` entry shape."""
    who_name = event.actor_email or "System"
    kind = kind_of(event.action)
    changes = _diff_changes(event.entity_type, event.entity_id, event.before, event.after)
    detail = ", ".join(f"{c['area']}: {c['to'] or c['from']}" for c in changes[:3])
    return {
        "id": str(event.id),
        "at": event.created_at.isoformat() if event.created_at else "",
        "who": {"name": who_name, "initials": _initials(who_name), "role": ""},
        "page": event.entity_type.replace("_", " ").title(),
        "kind": kind,
        "action": event.action,
        "detail": detail,
        "changes": changes,
    }


def filter_entries(
    entries: list[dict[str, Any]], *, kind: str | None = None, q: str | None = None
) -> list[dict[str, Any]]:
    """Filter serialized change-log entries by kind and/or free-text query."""
    out = entries
    if kind:
        out = [e for e in out if e["kind"] == kind]
    if q and q.strip():
        words = q.strip().lower().split()
        out = [
            e
            for e in out
            if all(
                w
                in " ".join(
                    [
                        e["who"]["name"],
                        e["kind"],
                        e["action"],
                        e["page"],
                        e["detail"],
                    ]
                ).lower()
                for w in words
            )
        ]
    return out


def to_csv(entries: list[dict[str, Any]]) -> str:
    """Render change-log entries as CSV for ``reports.download``."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["at", "who", "kind", "action", "page", "detail"])
    for e in entries:
        writer.writerow([e["at"], e["who"]["name"], e["kind"], e["action"], e["page"], e["detail"]])
    return buf.getvalue()
