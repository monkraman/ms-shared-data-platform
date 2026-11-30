"""Obligations (platform) and workspace_obligations, calendar_reminders (tenant RLS).

Revision ID: 0019_obligations
Revises: 0018_setup_tables
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0019_obligations"
down_revision: str | None = "0018_setup_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "obligations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("regime", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("to_whom", sa.String(120), nullable=False, server_default=""),
        sa.Column("deadline_rule", sa.String(120), nullable=False, server_default=""),
        sa.Column("route", sa.String(120), nullable=False, server_default=""),
        sa.Column("needs", postgresql.JSONB(), nullable=False, server_default="[]"),
        *_stamps(),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON obligations TO {RLS_ROLE}")

    op.create_table(
        "workspace_obligations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_workspace_obligations_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "obligation_id",
            sa.String(32),
            sa.ForeignKey(
                "obligations.id", ondelete="CASCADE", name="fk_workspace_obligations_obligation_id_obligations"
            ),
            nullable=False,
            index=True,
        ),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("owner", sa.String(120), nullable=False, server_default=""),
        sa.Column("status", sa.String(64), nullable=False, server_default="Scheduled"),
        sa.Column("tone", sa.String(16), nullable=False, server_default="grey"),
        sa.Column("pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title_override", sa.String(255), nullable=True),
        sa.Column("last_filed", postgresql.JSONB(), nullable=True),
        *_stamps(),
        sa.UniqueConstraint("tenant_id", "obligation_id", "due_date", name="uq_workspace_obligations_key"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON workspace_obligations TO {RLS_ROLE}")
    enable_tenant_rls(op, "workspace_obligations")

    op.create_table(
        "calendar_reminders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_calendar_reminders_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_calendar_reminders_user_id_users"),
            nullable=True,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        *_stamps(),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON calendar_reminders TO {RLS_ROLE}")
    enable_tenant_rls(op, "calendar_reminders")


def downgrade() -> None:
    disable_tenant_rls(op, "calendar_reminders")
    op.drop_table("calendar_reminders")
    disable_tenant_rls(op, "workspace_obligations")
    op.drop_table("workspace_obligations")
    op.drop_table("obligations")
