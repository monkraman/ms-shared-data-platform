"""Compliance obligations (platform), per-workspace deadlines, and personal calendar reminders (B6 T21)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import Date, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey


class Obligation(Timestamps, Base):
    """Platform-wide regulatory obligation definitions (no tenant RLS)."""

    __tablename__ = "obligations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    regime: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # filing | data | rule | review
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    to_whom: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    deadline_rule: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    route: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    needs: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)


class WorkspaceObligation(UUIDPrimaryKey, Timestamps, Base):
    """One client workspace's scheduled obligation with owner, status and last year's filing."""

    __tablename__ = "workspace_obligations"
    __table_args__ = (UniqueConstraint("tenant_id", "obligation_id", "due_date", name="uq_workspace_obligations_key"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    obligation_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("obligations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    owner: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="Scheduled", nullable=False)
    tone: Mapped[str] = mapped_column(String(16), default="grey", nullable=False)
    pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    title_override: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_filed: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)

    obligation: Mapped[Obligation] = relationship(lazy="joined")


class CalendarReminder(UUIDPrimaryKey, Timestamps, Base):
    """Personal calendar reminder in a workspace (tenant RLS)."""

    __tablename__ = "calendar_reminders"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)


def serialize_obligation(w: WorkspaceObligation) -> dict[str, Any]:
    ob = w.obligation
    return {
        "id": ob.id,
        "workspace_obligation_id": str(w.id),
        "kind": ob.kind,
        "date": w.due_date.isoformat(),
        "regime": ob.regime,
        "title": w.title_override or ob.title,
        "to_whom": ob.to_whom,
        "deadline_rule": ob.deadline_rule,
        "owner": w.owner,
        "status": w.status,
        "tone": w.tone,
        "to": ob.route,
        "pct": w.pct,
        "needs": list(ob.needs or []),
        "last": w.last_filed,
    }


def serialize_reminder(r: CalendarReminder) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "date": r.date.isoformat(),
        "title": r.title,
        "note": r.note,
        "user_id": str(r.user_id) if r.user_id else None,
    }


async def list_obligations(db: AsyncSession) -> dict[str, Any]:
    obs = list((await db.scalars(select(WorkspaceObligation).order_by(WorkspaceObligation.due_date))).all())
    rems = list((await db.scalars(select(CalendarReminder).order_by(CalendarReminder.date))).all())
    return {
        "obligations": [serialize_obligation(o) for o in obs],
        "reminders": [serialize_reminder(r) for r in rems],
    }


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def build_ics(
    obligations: list[dict[str, Any]], reminders: list[dict[str, Any]], *, cal_name: str = "Compliance Hub"
) -> str:
    """Build an iCalendar (.ics) feed for workspace obligations and personal reminders."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Compliance Hub//Obligations Calendar//EN",
        f"X-WR-CALNAME:{_ics_escape(cal_name)}",
    ]
    for item in [*obligations, *reminders]:
        dt = item["date"].replace("-", "")
        uid = f"{item.get('workspace_obligation_id') or item['id']}@compliance-hub"
        summary = item["title"]
        desc_parts = [p for p in (item.get("regime"), item.get("status"), item.get("owner"), item.get("note")) if p]
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTART;VALUE=DATE:{dt}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(' · '.join(desc_parts))}",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


async def store_platform(db: AsyncSession, items: list[dict[str, Any]]) -> int:
    for item in items:
        row = await db.get(Obligation, item["id"])
        if row is None:
            row = Obligation(
                id=item["id"],
                regime=item["regime"],
                kind=item["kind"],
                title=item["title"],
                to_whom=item.get("to_whom", ""),
                deadline_rule=item.get("deadline_rule", ""),
                route=item.get("to", ""),
                needs=list(item.get("needs") or []),
            )
            db.add(row)
        else:
            row.regime = item["regime"]
            row.kind = item["kind"]
            row.title = item["title"]
            row.to_whom = item.get("to_whom", "")
            row.deadline_rule = item.get("deadline_rule", "")
            row.route = item.get("to", "")
            row.needs = list(item.get("needs") or [])
    await db.flush()
    return len(items)
