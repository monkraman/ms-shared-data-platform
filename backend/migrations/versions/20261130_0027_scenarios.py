"""Saved scenarios table (tenant RLS).

Revision ID: 0027_scenarios
Revises: 0026_action_tracker_fields
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0027_scenarios"
down_revision: str | None = "0026_action_tracker_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_scenarios_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("owner", sa.String(255), nullable=False, server_default=""),
        sa.Column("changes", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("growth", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("uplift", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("pack_cost", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_scenarios_created_by_users"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON scenarios TO {RLS_ROLE}")
    enable_tenant_rls(op, "scenarios")


def downgrade() -> None:
    disable_tenant_rls(op, "scenarios")
    op.drop_table("scenarios")
