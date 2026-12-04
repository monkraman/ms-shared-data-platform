"""Assessment rules table (platform master: RAM, PPWR grades, 2030 recycled content), seeded from
app/modules/reference/assessment.json.

Revision ID: 0033_assessment_rules
Revises: 0032_horizon_milestones
Create Date: 2026-12-04
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE

revision: str = "0033_assessment_rules"
down_revision: str | None = "0032_horizon_milestones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REF = Path(__file__).resolve().parents[2] / "app" / "modules" / "reference" / "assessment.json"


def upgrade() -> None:
    table = op.create_table(
        "assessment_rules",
        sa.Column("section", sa.String(32), primary_key=True),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    ref = json.loads(_REF.read_text(encoding="utf-8"))
    op.bulk_insert(table, [{"section": k, "data": v} for k, v in ref.items()])
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON assessment_rules TO {RLS_ROLE}")


def downgrade() -> None:
    op.drop_table("assessment_rules")
