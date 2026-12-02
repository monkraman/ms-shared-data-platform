"""Validation rules table (platform master, V codes from standard_params.json + traces.json).

Revision ID: 0031_validation_rules
Revises: 0030_field_catalogue
Create Date: 2026-12-02
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE

revision: str = "0031_validation_rules"
down_revision: str | None = "0030_field_catalogue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APP_DIR = Path(__file__).resolve().parents[2] / "app"
_TRACES_REF = _APP_DIR / "client" / "reference" / "traces.json"
_PARAMS_REF = _APP_DIR / "quality" / "reference" / "standard_params.json"


def upgrade() -> None:
    rules_table = op.create_table(
        "validation_rules",
        sa.Column("code", sa.String(16), primary_key=True),
        sa.Column("dp", sa.String(16), nullable=False, server_default=""),
        sa.Column("name", sa.String(255), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("kind", sa.String(32), nullable=False, server_default=""),
        sa.Column("on", sa.String(32), nullable=False, server_default="component"),
        sa.Column("field", sa.String(64), nullable=False, server_default=""),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("scope", sa.String(64), nullable=False, server_default="All 7 markets"),
        sa.Column("severity", sa.String(16), nullable=False, server_default="error"),
        sa.Column("fail", sa.String(16), nullable=True),
        sa.Column("tags", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    dp_rules: list[dict[str, Any]] = json.loads(_TRACES_REF.read_text(encoding="utf-8"))["rules"]["dpValidation"]
    param_map: dict[str, dict[str, Any]] = json.loads(_PARAMS_REF.read_text(encoding="utf-8"))["rules"]

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in dp_rules:
        code = r["id"]
        seen.add(code)
        p = dict(param_map.get(code) or {})
        on = str(p.pop("on", "component"))
        field = str(p.pop("field", ""))
        kind = str(p.pop("check", ""))
        p.pop("_note", None)
        rows.append(
            {
                "code": code,
                "dp": r.get("dp") or "",
                "name": (r.get("title") or r.get("rule") or code)[:255],
                "description": r.get("rule") or r.get("text") or "",
                "kind": kind,
                "on": on,
                "field": field,
                "params": p,
                "scope": r.get("scope") or "All 7 markets",
                "severity": r.get("sev") or "error",
                "fail": r.get("fail"),
                "tags": list(r.get("tags") or []),
                "active": True,
            }
        )

    for code, raw_p in param_map.items():
        if code in seen:
            continue
        p = dict(raw_p)
        on = str(p.pop("on", "component"))
        field = str(p.pop("field", ""))
        kind = str(p.pop("check", ""))
        p.pop("_note", None)
        rows.append(
            {
                "code": code,
                "dp": "",
                "name": code,
                "description": "",
                "kind": kind,
                "on": on,
                "field": field,
                "params": p,
                "scope": "All 7 markets",
                "severity": "error",
                "fail": None,
                "tags": [],
                "active": True,
            }
        )

    if rows:
        op.bulk_insert(rules_table, rows)

    op.execute(f"GRANT SELECT, INSERT, UPDATE ON validation_rules TO {RLS_ROLE}")


def downgrade() -> None:
    op.drop_table("validation_rules")
