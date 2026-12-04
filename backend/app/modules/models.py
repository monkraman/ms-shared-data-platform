"""Action items: recommendations a client decides to act on, or tasks they add themselves."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey


class ActionItem(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "action_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # The recommendation it came from (for example "lightweight:HLA-KET-460-04"), if any.
    recommendation_id: Mapped[str | None] = mapped_column(String(160), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    regime: Mapped[str | None] = mapped_column(String(16))
    sku: Mapped[str | None] = mapped_column(String(64))
    impact_value: Mapped[float | None] = mapped_column(Float)
    impact_label: Mapped[str | None] = mapped_column(String(64))
    currency: Mapped[str | None] = mapped_column(String(3))
    owner: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    assignee_id: Mapped[str | None] = mapped_column(String(32))
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)
    assigned_by: Mapped[str | None] = mapped_column(String(255))
    assigned_on: Mapped[date | None] = mapped_column(Date)
    updated_on: Mapped[date | None] = mapped_column(Date)
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    nudges: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    shelved_by: Mapped[str | None] = mapped_column(String(255))
    shelved_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


class Scenario(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "scenarios"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    changes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    growth: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    uplift: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    pack_cost: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


class HorizonLeadClass(Base):
    """Platform reference: standard lead-time classes for upcoming requirements."""

    __tablename__ = "horizon_lead_classes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    months: Mapped[int] = mapped_column(Integer, nullable=False)
    owner: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    client_action: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tool_action: Mapped[str] = mapped_column(Text, default="", nullable=False)
    done_when: Mapped[str] = mapped_column(Text, default="", nullable=False)
    why: Mapped[str] = mapped_column(Text, default="", nullable=False)
    color: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class HorizonRequirement(UUIDPrimaryKey, Timestamps, Base):
    """Tenant-scoped tracked upcoming regulatory requirements."""

    __tablename__ = "horizon_requirements"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_horizon_requirements_tenant_code"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    stage: Mapped[str] = mapped_column(String(64), default="Published", nullable=False)
    applies_on: Mapped[date | None] = mapped_column(Date)
    date_label: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    needs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    dps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    affects: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    means: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    outlook: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ComplianceRisk(UUIDPrimaryKey, Timestamps, Base):
    """Tenant-scoped compliance risks linked to obligations."""

    __tablename__ = "compliance_risks"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_compliance_risks_tenant_code"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    obligation_code: Mapped[str] = mapped_column(String(32), nullable=False)
    level: Mapped[str] = mapped_column(String(24), default="soon", nullable=False)
    certainty: Mapped[str] = mapped_column(String(64), default="In force", nullable=False)
    impact_if_ignored: Mapped[str] = mapped_column(Text, default="", nullable=False)
    why: Mapped[str] = mapped_column(Text, default="", nullable=False)
    packs: Mapped[str] = mapped_column(Text, default="", nullable=False)
    action_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    link_to: Mapped[str] = mapped_column(String(160), default="", nullable=False)


class HorizonMilestone(Timestamps, Base):
    """A regulation milestone on the horizon (platform master, no tenant RLS; migration 0032).

    Its data points are either listed (``data_points``) or every data point whose dictionary date is
    ``dp_applies_from``.
    """

    __tablename__ = "horizon_milestones"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    regulation: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    module: Mapped[str] = mapped_column(String(8), nullable=False)
    countries: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    data_points: Mapped[list[str] | None] = mapped_column(JSONType)
    dp_applies_from: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AssessmentRule(Timestamps, Base):
    """One section of the per-SKU assessment rules (``ram``, ``ppwr_grade``, ``recycled_content``);
    platform master, no tenant RLS (migration 0033)."""

    __tablename__ = "assessment_rules"

    section: Mapped[str] = mapped_column(String(32), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
