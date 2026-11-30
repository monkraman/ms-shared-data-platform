"""Dataset versions (tenant RLS): frozen snapshots for filings and reports.

Revision ID: 0021_dataset_versions
Revises: 0020_files
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0021_dataset_versions"
down_revision: str | None = "0020_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_dataset_versions_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("period", sa.String(32), nullable=False, server_default=""),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "locked_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_dataset_versions_locked_by_users"),
            nullable=True,
        ),
        sa.Column("locked_by_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "unlocked_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_dataset_versions_unlocked_by_users"),
            nullable=True,
        ),
        sa.Column("unlocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "version", name="uq_dataset_versions_tenant_version"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON dataset_versions TO {RLS_ROLE}")
    enable_tenant_rls(op, "dataset_versions")


def downgrade() -> None:
    disable_tenant_rls(op, "dataset_versions")
    op.drop_table("dataset_versions")
