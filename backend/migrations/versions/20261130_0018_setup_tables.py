"""Workspace setup columns on legal_entities and memberships (B6 T20).

Revision ID: 0018_setup_tables
Revises: 0017_notifications
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018_setup_tables"
down_revision: str | None = "0017_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("legal_entities", sa.Column("producer_role", sa.String(64), nullable=False, server_default=""))
    op.add_column("legal_entities", sa.Column("company_size", sa.String(24), nullable=False, server_default=""))
    op.add_column("legal_entities", sa.Column("reporting_year", sa.Integer(), nullable=True))
    op.add_column("legal_entities", sa.Column("turnover_gbp", sa.Float(), nullable=True))

    op.add_column("memberships", sa.Column("title", sa.String(120), nullable=False, server_default=""))
    op.add_column("memberships", sa.Column("owns", sa.String(255), nullable=False, server_default=""))
    op.add_column("memberships", sa.Column("data_owner", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("memberships", sa.Column("countries", sa.ARRAY(sa.String(2)), nullable=False, server_default="{}"))
    op.add_column("memberships", sa.Column("focus", sa.String(24), nullable=False, server_default="country"))
    op.add_column("memberships", sa.Column("covers", postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("memberships", "covers")
    op.drop_column("memberships", "focus")
    op.drop_column("memberships", "countries")
    op.drop_column("memberships", "data_owner")
    op.drop_column("memberships", "owns")
    op.drop_column("memberships", "title")

    op.drop_column("legal_entities", "turnover_gbp")
    op.drop_column("legal_entities", "reporting_year")
    op.drop_column("legal_entities", "company_size")
    op.drop_column("legal_entities", "producer_role")
