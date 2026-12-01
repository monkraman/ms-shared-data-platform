"""Field catalogue table and active flag on data_points (platform masters).

Revision ID: 0030_field_catalogue
Revises: 0029_action_status_steps
Create Date: 2026-12-01
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE

revision: str = "0030_field_catalogue"
down_revision: str | None = "0029_action_status_steps"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REF_DIR = Path(__file__).resolve().parents[2] / "app" / "catalog" / "reference"


def upgrade() -> None:
    op.add_column(
        "data_points",
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    fields_table = op.create_table(
        "fields",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column(
            "dp",
            sa.String(8),
            sa.ForeignKey("data_points.code", ondelete="SET NULL", name="fk_fields_dp_data_points"),
            nullable=True,
        ),
        sa.Column("level", sa.String(32), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("allowed", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # Seed any data points from data-points.json that are missing in the table.
    dp_table = sa.table(
        "data_points",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("source", sa.String),
        sa.column("system_field", sa.String),
        sa.column("outputs", sa.ARRAY(sa.String)),
        sa.column("countries", sa.ARRAY(sa.String)),
        sa.column("applies_from", sa.String),
        sa.column("active", sa.Boolean),
    )
    points = json.loads((_REF_DIR / "data-points.json").read_text(encoding="utf-8"))["data_points"]
    if points:
        stmt = postgresql.insert(dp_table).values(
            [
                {
                    "code": d["code"],
                    "name": d["name"],
                    "description": d.get("description") or "",
                    "source": d["source"],
                    "system_field": d.get("system_field"),
                    "outputs": d.get("outputs") or [],
                    "countries": d.get("countries") or [],
                    "applies_from": d.get("applies_from"),
                    "active": True,
                }
                for d in points
            ]
        )
        op.execute(stmt.on_conflict_do_nothing(index_elements=["code"]))

    raw_fields: dict[str, dict[str, str | None]] = json.loads((_REF_DIR / "fields.json").read_text(encoding="utf-8"))
    if raw_fields:
        op.bulk_insert(
            fields_table,
            [
                {
                    "key": key,
                    "label": info["label"],
                    "dp": info.get("dp"),
                    "level": info["level"],
                    "type": info["type"],
                    "allowed": info.get("allowed"),
                    "active": True,
                }
                for key, info in raw_fields.items()
            ],
        )

    op.execute(f"GRANT SELECT, INSERT, UPDATE ON fields TO {RLS_ROLE}")
    op.execute(f"GRANT INSERT, UPDATE ON data_points TO {RLS_ROLE}")


def downgrade() -> None:
    op.drop_table("fields")
    op.drop_column("data_points", "active")
