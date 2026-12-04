"""Horizon milestones table (platform master, seeded from app/modules/reference/horizon.json).

Revision ID: 0032_horizon_milestones
Revises: 0031_validation_rules
Create Date: 2026-12-04
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE

revision: str = "0032_horizon_milestones"
down_revision: str | None = "0031_validation_rules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REF = Path(__file__).resolve().parents[2] / "app" / "modules" / "reference" / "horizon.json"


def upgrade() -> None:
    table = op.create_table(
        "horizon_milestones",
        sa.Column("id", sa.String(48), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("regulation", sa.String(32), nullable=False, server_default=""),
        sa.Column("module", sa.String(8), nullable=False),
        sa.Column("countries", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("data_points", postgresql.JSONB(), nullable=True),
        sa.Column("dp_applies_from", sa.String(32), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    ref: dict[str, Any] = json.loads(_REF.read_text(encoding="utf-8"))
    rows = [
        {
            "id": m["id"],
            "date": date.fromisoformat(m["date"]),
            "title": m["title"],
            "regulation": m.get("regulation", ""),
            "module": m["module"],
            "countries": list(m.get("countries") or []),
            "data_points": m.get("data_points"),
            "dp_applies_from": m.get("dp_applies_from"),
            "note": m.get("note", ""),
            "sort": i,
            "active": True,
        }
        for i, m in enumerate(ref["milestones"])
    ]
    if rows:
        op.bulk_insert(table, rows)
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON horizon_milestones TO {RLS_ROLE}")


def downgrade() -> None:
    op.drop_table("horizon_milestones")
