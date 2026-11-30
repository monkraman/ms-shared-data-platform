"""Platform tables: tenants, users and memberships, plus each tenant's legal entities.

Tenants, users and memberships are identity tables, read before a tenant is chosen (for
example at sign-in), so they are not under tenant RLS. Only platform repositories touch
them. ``legal_entities`` is tenant data and has RLS.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey, utcnow


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    # Store the value ("org_admin"), not the member name, as a plain checked string.
    return Enum(cls, name=name, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e])


class TenantStatus(enum.StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"


class UserStatus(enum.StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    DISABLED = "disabled"


class TenantRole(enum.StrEnum):
    """Roles inside one client workspace."""

    ORG_ADMIN = "org_admin"
    # The client's own admins: everything an org admin does except connections and adding admins.
    ADMIN = "admin"
    # Monk Spaces staff working in the client workspaces they are assigned to.
    CONSULTANT = "consultant"
    ANALYST = "analyst"
    VIEWER = "viewer"


class Tenant(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[TenantStatus] = mapped_column(
        _enum(TenantStatus, "tenant_status"), default=TenantStatus.DRAFT, nullable=False
    )
    sector: Mapped[str] = mapped_column(String(64), default="Other", nullable=False)
    brand_color: Mapped[str] = mapped_column(String(7), default="#1b3c6d", nullable=False)
    # An https URL or a small data: image URI (object storage comes later).
    logo_url: Mapped[str | None] = mapped_column(Text)
    countries: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list, nullable=False)
    modules: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list, nullable=False)
    # Data collection for a requirement starts this many months before it applies.
    horizon_lead_months: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    doc_signatory: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    legal_entities: Mapped[list[LegalEntity]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="LegalEntity.created_at"
    )


class LegalEntity(UUIDPrimaryKey, Timestamps, Base):
    """A company within a client that has its own EPR obligations (tenant data, RLS)."""

    __tablename__ = "legal_entities"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    registration_number: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    producer_role: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    company_size: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    reporting_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    turnover_gbp: Mapped[float | None] = mapped_column(Float, nullable=True)


class User(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "users"

    # Stored lower-case; uniqueness is case-insensitive because of that.
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        _enum(UserStatus, "user_status"), default=UserStatus.INVITED, nullable=False
    )
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sign_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list[Membership]] = relationship(back_populates="user", lazy="selectin")


class Membership(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[TenantRole] = mapped_column(_enum(TenantRole, "tenant_role"), nullable=False)
    title: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    owns: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    data_owner: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    countries: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list, nullable=False)
    focus: Mapped[str] = mapped_column(String(24), default="country", nullable=False)
    covers: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)

    user: Mapped[User] = relationship(back_populates="memberships")
    tenant: Mapped[Tenant] = relationship(lazy="joined")


class RefreshToken(UUIDPrimaryKey, Base):
    """Long-lived sign-in session, sent as an httpOnly cookie; only its SHA-256 hash is stored."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tenants.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
