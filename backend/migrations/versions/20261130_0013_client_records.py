"""Client records (tenant RLS): a workspace's records for the Traces frontend, one JSON document per area.

Revision ID: 0013_client_records
Revises: 0012_partners
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0013_client_records"
down_revision: str | None = "0012_partners"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "client_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_client_records_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("area", sa.String(64), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "updated_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_client_records_updated_by_users"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "area", name="uq_client_records_tenant_area"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON client_records TO {RLS_ROLE}")
    enable_tenant_rls(op, "client_records")


def downgrade() -> None:
    disable_tenant_rls(op, "client_records")
    op.drop_table("client_records")
