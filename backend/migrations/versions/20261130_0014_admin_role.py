"""Admin role: the client's own admins (Traces "Admin"), between org admin and analyst.

Revision ID: 0014_admin_role
Revises: 0013_client_records
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014_admin_role"
down_revision: str | None = "0013_client_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_memberships_tenant_role", "memberships", type_="check")
    op.create_check_constraint(
        "ck_memberships_tenant_role",
        "memberships",
        "role IN ('org_admin', 'admin', 'consultant', 'analyst', 'viewer')",
    )


def downgrade() -> None:
    op.execute("UPDATE memberships SET role = 'analyst' WHERE role = 'admin'")
    op.drop_constraint("ck_memberships_tenant_role", "memberships", type_="check")
    op.create_check_constraint(
        "ck_memberships_tenant_role", "memberships", "role IN ('org_admin', 'consultant', 'analyst', 'viewer')"
    )
