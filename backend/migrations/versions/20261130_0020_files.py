"""Files table (tenant RLS): uploaded evidence, reports and issued DoCs.

Revision ID: 0020_files
Revises: 0019_obligations
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0020_files"
down_revision: str | None = "0019_obligations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_files_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="evidence"),
        sa.Column("linked_type", sa.String(32), nullable=True),
        sa.Column("linked_id", sa.String(120), nullable=True),
        sa.Column(
            "uploaded_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_files_uploaded_by_users"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON files TO {RLS_ROLE}")
    enable_tenant_rls(op, "files")


def downgrade() -> None:
    disable_tenant_rls(op, "files")
    op.drop_table("files")
