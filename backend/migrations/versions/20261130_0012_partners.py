"""Partners (tenant RLS): a client's suppliers and its own factories.

Revision ID: 0012_partners
Revises: 0011_ensure_rls_role
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0012_partners"
down_revision: str | None = "0011_ensure_rls_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "partners",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_partners_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("country", sa.String(2), nullable=False, server_default=""),
        sa.Column("city", sa.String(128), nullable=False, server_default=""),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "kind", "code", name="uq_partners_tenant_kind_code"),
        sa.CheckConstraint("kind IN ('supplier', 'plant')", name="ck_partners_kind"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON partners TO {RLS_ROLE}")
    enable_tenant_rls(op, "partners")


def downgrade() -> None:
    disable_tenant_rls(op, "partners")
    op.drop_table("partners")
