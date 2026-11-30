"""Declarations of Conformity table and workspace signatory column (tenant RLS, B7 T26).

Revision ID: 0023_docs
Revises: 0022_filings
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0023_docs"
down_revision: str | None = "0022_filings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("doc_signatory", sa.String(255), nullable=False, server_default=""))

    op.create_table(
        "docs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_docs_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("lang", sa.String(4), nullable=False, server_default="en"),
        sa.Column("reference", sa.String(64), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("signatory", sa.String(255), nullable=False, server_default=""),
        sa.Column(
            "signed_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_docs_signed_by_users"),
            nullable=True,
        ),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("files.id", ondelete="SET NULL", name="fk_docs_file_id_files"),
            nullable=True,
        ),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_docs_tenant_sku"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON docs TO {RLS_ROLE}")
    enable_tenant_rls(op, "docs")


def downgrade() -> None:
    disable_tenant_rls(op, "docs")
    op.drop_table("docs")
    op.drop_column("tenants", "doc_signatory")
