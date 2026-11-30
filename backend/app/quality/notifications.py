"""Workspace notifications and daily data-request reminders (B4).

No email yet: notifications only, as the client asked. The daily ``requests.remind`` job marks
overdue requests and creates reminder notifications every ``REMIND_EVERY`` days until answered.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.jobs import Job, job_handler
from app.quality.requests import DataRequest

REMIND_EVERY_DAYS = 3


class Notification(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "notifications"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    role: Mapped[str | None] = mapped_column(String(24), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(String(255), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def serialize(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "user_id": str(n.user_id) if n.user_id else None,
        "role": n.role,
        "kind": n.kind,
        "text": n.text,
        "link": n.link,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


async def list_notifications(db: AsyncSession, user_id: uuid.UUID) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(or_(Notification.user_id == user_id, Notification.user_id.is_(None)))
        .order_by(Notification.created_at.desc())
    )
    return list((await db.scalars(stmt)).all())


def check_reminders(
    requests: list[DataRequest],
    *,
    now: datetime | None = None,
    remind_every_days: int = REMIND_EVERY_DAYS,
) -> list[Notification]:
    """Pure reminder pass: marks overdue requests and returns new Notification rows to persist."""
    now = now or datetime.now(UTC)
    today = now.date()
    created: list[Notification] = []
    for req in requests:
        if req.status not in ("sent", "overdue"):
            continue
        if req.due_date and req.due_date < today:
            req.status = "overdue"
        last = req.last_reminded_at or req.sent_at
        if (now - last).days >= remind_every_days:
            req.last_reminded_at = now
            n_items = len(req.items)
            noun = "item" if n_items == 1 else "items"
            label = "Overdue reminder" if req.status == "overdue" else "Reminder"
            created.append(
                Notification(
                    tenant_id=req.tenant_id,
                    user_id=req.sent_by,
                    role="analyst",
                    kind="overdue" if req.status == "overdue" else "reminder",
                    text=f"{label}: {req.target} has {n_items} unanswered {noun}.",
                    link="/gaps?show=requests",
                )
            )
    return created


async def process_request_reminders(
    db: AsyncSession, *, now: datetime | None = None, remind_every_days: int = REMIND_EVERY_DAYS
) -> dict[str, int]:
    rows = list((await db.scalars(select(DataRequest).where(DataRequest.status.in_(["sent", "overdue"])))).all())
    notes = check_reminders(rows, now=now, remind_every_days=remind_every_days)
    for n in notes:
        db.add(n)
    await db.flush()
    return {"checked": len(rows), "reminded": len(notes)}


@job_handler("requests.remind")
async def _run_reminders(session: AsyncSession, job: Job) -> dict[str, Any]:
    return await process_request_reminders(session)
