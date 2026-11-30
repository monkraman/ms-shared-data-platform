"""Extend action_items with tracker steps history, assignee, nudges and shelving.

Revision ID: 0026_action_tracker_fields
Revises: 0025_writeback_items
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_action_tracker_fields"
down_revision: str | None = "0025_writeback_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("action_items", "status", type_=sa.String(24), existing_type=sa.String(16), nullable=False)
    op.add_column("action_items", sa.Column("assignee_id", sa.String(32), nullable=True))
    op.add_column("action_items", sa.Column("assigned_by", sa.String(255), nullable=True))
    op.add_column("action_items", sa.Column("assigned_on", sa.Date(), nullable=True))
    op.add_column("action_items", sa.Column("updated_on", sa.Date(), nullable=True))
    op.add_column(
        "action_items",
        sa.Column("history", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "action_items",
        sa.Column("nudges", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column("action_items", sa.Column("shelved_by", sa.String(255), nullable=True))
    op.add_column("action_items", sa.Column("shelved_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("action_items", "shelved_on")
    op.drop_column("action_items", "shelved_by")
    op.drop_column("action_items", "nudges")
    op.drop_column("action_items", "history")
    op.drop_column("action_items", "updated_on")
    op.drop_column("action_items", "assigned_on")
    op.drop_column("action_items", "assigned_by")
    op.drop_column("action_items", "assignee_id")
    op.alter_column("action_items", "status", type_=sa.String(16), existing_type=sa.String(24), nullable=False)
