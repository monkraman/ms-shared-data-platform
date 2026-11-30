"""Filings table (tenant RLS): submitted reports, receipts and invoices.

Revision ID: 0022_filings
Revises: 0021_dataset_versions
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0022_filings"
down_revision: str | None = "0021_dataset_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "filings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_filings_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "obligation_id",
            sa.String(32),
            sa.ForeignKey("obligations.id", ondelete="SET NULL", name="fk_filings_obligation_id_obligations"),
            nullable=True,
        ),
        sa.Column("period", sa.String(32), nullable=False, server_default=""),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("files.id", ondelete="SET NULL", name="fk_filings_file_id_files"),
            nullable=True,
        ),
        sa.Column(
            "submitted_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_filings_submitted_by_users"),
            nullable=True,
        ),
        sa.Column("submitted_by_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("receipt", sa.String(120), nullable=False, server_default=""),
        sa.Column("invoice", sa.String(120), nullable=False, server_default=""),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON filings TO {RLS_ROLE}")
    enable_tenant_rls(op, "filings")


def downgrade() -> None:
    disable_tenant_rls(op, "filings")
    op.drop_table("filings")
