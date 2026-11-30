"""Regime registry (platform data): regimes, their dated rate sets and FX rates.

Revision ID: 0015_regime_registry
Revises: 0014_admin_role
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenancy import RLS_ROLE

revision: str = "0015_regime_registry"
down_revision: str | None = "0014_admin_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "regimes",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("country", sa.String(8), nullable=False),
        sa.Column("module", sa.String(8), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("unit", sa.String(8), nullable=False),
        sa.Column("rating", sa.String(8), nullable=False),
        sa.Column("charges", sa.String(16), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default=""),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        *_stamps(),
    )
    op.create_table(
        "regime_rate_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "regime_id",
            sa.String(32),
            sa.ForeignKey("regimes.id", ondelete="CASCADE", name="fk_regime_rate_sets_regime_id_regimes"),
            nullable=False,
            index=True,
        ),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("rates", postgresql.JSONB(), nullable=False),
        sa.Column("modulation", postgresql.JSONB(), nullable=True),
        sa.Column("rating", sa.String(8), nullable=True),
        *_stamps(),
    )
    op.create_table(
        "fx_rates",
        sa.Column("on", sa.Date(), primary_key=True),
        sa.Column("currency", sa.String(3), primary_key=True),
        sa.Column("per_eur", sa.Float(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default=""),
    )
    # Every workspace reads them; only platform sessions (seed, platform admins) change them.
    op.execute(f"GRANT SELECT ON regimes, regime_rate_sets, fx_rates TO {RLS_ROLE}")
    op.execute(f"GRANT INSERT, UPDATE, DELETE ON regimes, regime_rate_sets, fx_rates TO {RLS_ROLE}")


def downgrade() -> None:
    op.drop_table("fx_rates")
    op.drop_table("regime_rate_sets")
    op.drop_table("regimes")
