"""Action items: allow the tracker's steps as statuses (T29 writes Proposed, Accepted, In trial, Verified).

The check constraint from 0008 only allowed open, in_progress and done, so moving a tracked action to its next
step failed.

Revision ID: 0029_action_status_steps
Revises: 0028_horizon_risk
Create Date: 2026-12-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0029_action_status_steps"
down_revision: str | None = "0028_horizon_risk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = ("open", "in_progress", "done", "Proposed", "Accepted", "In trial", "Verified")


def upgrade() -> None:
    op.drop_constraint("ck_action_items_status", "action_items", type_="check")
    allowed = ", ".join(f"'{s}'" for s in STATUSES)
    op.create_check_constraint("ck_action_items_status", "action_items", f"status IN ({allowed})")


def downgrade() -> None:
    op.execute("UPDATE action_items SET status = 'open' WHERE status IN ('Proposed', 'Accepted')")
    op.execute("UPDATE action_items SET status = 'in_progress' WHERE status = 'In trial'")
    op.execute("UPDATE action_items SET status = 'done' WHERE status = 'Verified'")
    op.drop_constraint("ck_action_items_status", "action_items", type_="check")
    op.create_check_constraint("ck_action_items_status", "action_items", "status IN ('open', 'in_progress', 'done')")
