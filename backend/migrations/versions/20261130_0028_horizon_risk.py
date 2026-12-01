"""Horizon lead classes (platform) and horizon requirements + compliance risks (tenant RLS).

Revision ID: 0028_horizon_risk
Revises: 0027_scenarios
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenancy import RLS_ROLE, disable_tenant_rls, enable_tenant_rls

revision: str = "0028_horizon_risk"
down_revision: str | None = "0027_scenarios"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "horizon_lead_classes",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("owner", sa.String(64), nullable=False, server_default=""),
        sa.Column("client_action", sa.Text(), nullable=False, server_default=""),
        sa.Column("tool_action", sa.Text(), nullable=False, server_default=""),
        sa.Column("done_when", sa.Text(), nullable=False, server_default=""),
        sa.Column("why", sa.Text(), nullable=False, server_default=""),
        sa.Column("color", sa.String(32), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "horizon_requirements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_horizon_requirements_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("regime", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False, server_default="Published"),
        sa.Column("applies_on", sa.Date(), nullable=True),
        sa.Column("date_label", sa.String(64), nullable=False, server_default=""),
        sa.Column("needs", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("dps", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("affects", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("source", sa.String(160), nullable=False, server_default=""),
        sa.Column("means", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("outlook", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_horizon_requirements_tenant_code"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON horizon_requirements TO {RLS_ROLE}")
    enable_tenant_rls(op, "horizon_requirements")

    op.create_table(
        "compliance_risks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_compliance_risks_tenant_id_tenants"),
            nullable=False,
            index=True,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("obligation_code", sa.String(32), nullable=False),
        sa.Column("level", sa.String(24), nullable=False, server_default="soon"),
        sa.Column("certainty", sa.String(64), nullable=False, server_default="In force"),
        sa.Column("impact_if_ignored", sa.Text(), nullable=False, server_default=""),
        sa.Column("why", sa.Text(), nullable=False, server_default=""),
        sa.Column("packs", sa.Text(), nullable=False, server_default=""),
        sa.Column("action_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("owner", sa.String(160), nullable=False, server_default=""),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("link_to", sa.String(160), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_compliance_risks_tenant_code"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON compliance_risks TO {RLS_ROLE}")
    enable_tenant_rls(op, "compliance_risks")


def downgrade() -> None:
    disable_tenant_rls(op, "compliance_risks")
    op.drop_table("compliance_risks")
    disable_tenant_rls(op, "horizon_requirements")
    op.drop_table("horizon_requirements")
    op.drop_table("horizon_lead_classes")
