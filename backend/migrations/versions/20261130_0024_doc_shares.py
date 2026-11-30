"""DoC shares table (tenant RLS): records DoC sharing without sending email yet.

Revision ID: 0024_doc_shares
Revises: 0023_docs
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0024_doc_shares"
down_revision: str | None = "0023_docs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "doc_shares",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_doc_shares_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "doc_id",
            sa.Uuid(),
            sa.ForeignKey("docs.id", ondelete="CASCADE", name="fk_doc_shares_doc_id_docs"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "requested_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_doc_shares_requested_by_users"),
            nullable=True,
        ),
        sa.Column("sent_to", sa.String(320), nullable=False),
        sa.Column("lang", sa.String(4), nullable=False, server_default="en"),
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("files.id", ondelete="SET NULL", name="fk_doc_shares_file_id_files"),
            nullable=True,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON doc_shares TO {RLS_ROLE}")
    enable_tenant_rls(op, "doc_shares")


def downgrade() -> None:
    disable_tenant_rls(op, "doc_shares")
    op.drop_table("doc_shares")
