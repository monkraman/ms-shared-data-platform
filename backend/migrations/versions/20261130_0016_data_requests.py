"""Data requests and answers (tenant RLS): vendor and department data requests.

Revision ID: 0016_data_requests
Revises: 0015_regime_registry
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0016_data_requests"
down_revision: str | None = "0015_regime_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "data_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_data_requests_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("target_type", sa.String(16), nullable=False),
        sa.Column("target", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="sent"),
        sa.Column(
            "sent_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_data_requests_sent_by_users"),
            nullable=True,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reminded_at", sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON data_requests TO {RLS_ROLE}")
    enable_tenant_rls(op, "data_requests")

    op.create_table(
        "data_request_answers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_data_request_answers_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "request_id",
            sa.Uuid(),
            sa.ForeignKey(
                "data_requests.id", ondelete="CASCADE", name="fk_data_request_answers_request_id_data_requests"
            ),
            nullable=False,
            index=True,
        ),
        sa.Column("rid", sa.String(64), nullable=False),
        sa.Column("field", sa.String(64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("answered_by", sa.String(120), nullable=True),
        *_stamps(),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON data_request_answers TO {RLS_ROLE}")
    enable_tenant_rls(op, "data_request_answers")


def downgrade() -> None:
    disable_tenant_rls(op, "data_request_answers")
    op.drop_table("data_request_answers")
    disable_tenant_rls(op, "data_requests")
    op.drop_table("data_requests")
