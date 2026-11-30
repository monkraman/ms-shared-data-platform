"""Write-back queue table (tenant RLS): corrections queued for SAP and Trace One.

Revision ID: 0025_writeback_items
Revises: 0024_doc_shares
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0025_writeback_items"
down_revision: str | None = "0024_doc_shares"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "writeback_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_writeback_items_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("rid", sa.String(64), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False, server_default=""),
        sa.Column("field", sa.String(64), nullable=False),
        sa.Column("system_value", sa.Text(), nullable=False, server_default=""),
        sa.Column("platform_value", sa.Text(), nullable=False),
        sa.Column("why", sa.Text(), nullable=False, server_default=""),
        sa.Column("system", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="accepted"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_writeback_items_created_by_users"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON writeback_items TO {RLS_ROLE}")
    enable_tenant_rls(op, "writeback_items")


def downgrade() -> None:
    disable_tenant_rls(op, "writeback_items")
    op.drop_table("writeback_items")
