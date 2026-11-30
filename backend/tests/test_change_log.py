"""Unit tests for change log serialization, filtering, and CSV export (T31)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.client.change_log import KINDS, filter_entries, kind_of, serialize_event, to_csv
from app.core.audit import AuditEvent


def test_change_log_mapping_filter_and_csv() -> None:
    assert kind_of("doc.signed") == "Signed"
    assert kind_of("dataset.locked") == "Approved"
    assert kind_of("request.sent") == "Sent"
    assert kind_of("report.uk_rpd_exported") == "Downloaded"
    assert kind_of("file.uploaded") == "Uploaded"
    assert kind_of("scenario.deleted") == "Removed"
    assert kind_of("action.updated") == "Changed"
    assert all(k in KINDS for k in ("Signed", "Approved", "Sent", "Downloaded", "Uploaded", "Removed", "Changed"))

    ev = AuditEvent(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        actor_email="anna.morgan@example.com",
        action="action.step_moved",
        entity_type="action_item",
        entity_id="R1",
        before={"status": "Proposed"},
        after={"status": "Accepted"},
        created_at=datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
    )
    entry = serialize_event(ev)
    assert entry["who"]["initials"] == "AM"
    assert entry["kind"] == "Changed"
    assert entry["changes"] == [{"area": "Action Item · status", "item": "R1", "from": "Proposed", "to": "Accepted"}]

    assert len(filter_entries([entry], kind="Changed", q="anna")) == 1
    assert len(filter_entries([entry], kind="Signed")) == 0
    csv_text = to_csv([entry])
    assert csv_text.startswith("at,who,kind,action,page,detail\n")
    assert "anna.morgan@example.com,Changed,action.step_moved" in csv_text
