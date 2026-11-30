"""Unit tests for the action tracker service (T29)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app.core.errors import ProblemError
from app.modules.actions import action_out, add_nudge, apply_seed_record, move_step, set_shelved
from app.modules.models import ActionItem


def test_action_tracker_steps_nudges_shelve_and_seed() -> None:
    item = ActionItem(tenant_id=uuid.uuid4(), title="Reduce sleeve coverage", detail="")
    apply_seed_record(
        item,
        {
            "id": "R1",
            "status": "Accepted",
            "owner": "OG",
            "due": "2027-03-31",
            "updated": "2026-11-18",
            "assigned": {"by": "Anna Morgan", "on": "2026-11-10"},
            "history": [
                {"st": "Proposed", "who": "Anna Morgan", "on": "2026-11-10"},
                {"st": "Accepted", "who": "Oliver Grant", "on": "2026-11-18"},
            ],
        },
        {"title": "Reduce PET sleeve coverage", "type": "ram", "sku": "S1"},
    )
    assert item.status == "Accepted"
    assert item.assignee_id == "OG"
    assert item.due_date == date(2027, 3, 31)
    assert len(item.history) == 2

    move_step(item, status="In trial", actor="Oliver Grant", on=date(2026, 11, 24))
    assert item.status == "In trial"
    assert item.history[-1] == {"st": "In trial", "who": "Oliver Grant", "on": "2026-11-24"}

    with pytest.raises(ProblemError):
        move_step(item, status="Unknown", actor="Oliver Grant")

    nudge = add_nudge(item, by="Anna Morgan", to="Oliver Grant", on=date(2026, 11, 25))
    assert nudge == {"by": "Anna Morgan", "to": "Oliver Grant", "on": "2026-11-25"}
    assert len(item.nudges) == 1

    set_shelved(item, shelved=True, actor="Anna Morgan", on=date(2026, 11, 26))
    out = action_out(item)
    assert out["shelved"] == {"by": "Anna Morgan", "on": "2026-11-26"}

    set_shelved(item, shelved=False, actor="Anna Morgan", on=date(2026, 11, 27))
    assert action_out(item)["shelved"] is None
