"""Data requests to vendors and internal departments, and their answers (B4).

Replaces the frontend's computed ``vendorRequests()`` (``dpRequests.js``) and ``sent``/``responses``
local-storage state with real database tables (``data_requests``, ``data_request_answers``, tenant RLS).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey


class DataRequest(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "data_requests"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)  # vendor | department
    target: Mapped[str] = mapped_column(String(64), nullable=False)  # partner code (V-*) or department name
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # collection | missing_data | confirmation
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="sent", nullable=False)  # sent|answered|withdrawn|overdue
    sent_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    answers: Mapped[list[DataRequestAnswer]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="DataRequestAnswer.created_at"
    )


class DataRequestAnswer(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "data_request_answers"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("data_requests.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rid: Mapped[str] = mapped_column(String(64), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    answered_by: Mapped[str | None] = mapped_column(String(120), nullable=True)

    request: Mapped[DataRequest] = relationship(back_populates="answers")


def serialize(req: DataRequest) -> dict[str, Any]:
    return {
        "id": str(req.id),
        "target_type": req.target_type,
        "target": req.target,
        "kind": req.kind,
        "items": req.items,
        "due_date": req.due_date.isoformat() if req.due_date else None,
        "status": req.status,
        "sent_by": str(req.sent_by) if req.sent_by else None,
        "sent_at": req.sent_at.isoformat(),
        "answered_at": req.answered_at.isoformat() if req.answered_at else None,
        "last_reminded_at": req.last_reminded_at.isoformat() if req.last_reminded_at else None,
        "answers": [
            {
                "id": str(a.id),
                "rid": a.rid,
                "field": a.field,
                "value": a.value,
                "file_id": str(a.file_id) if a.file_id else None,
                "answered_by": a.answered_by,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in req.answers
        ],
    }


async def list_requests(db: AsyncSession) -> list[DataRequest]:
    rows = list((await db.scalars(select(DataRequest).order_by(DataRequest.sent_at.desc()))).all())
    for r in rows:
        await db.refresh(r, ["answers"])
    return rows


async def create_request(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    target_type: str,
    target: str,
    kind: str,
    items: list[dict[str, Any]],
    due_date: date | None = None,
    sent_by: uuid.UUID | None = None,
    sent_at: datetime | None = None,
) -> DataRequest:
    row = DataRequest(
        tenant_id=tenant_id,
        target_type=target_type,
        target=target,
        kind=kind,
        items=items,
        due_date=due_date,
        status="sent",
        sent_by=sent_by,
        sent_at=sent_at or datetime.now(UTC),
    )
    db.add(row)
    await db.flush()
    await db.refresh(row, ["answers"])
    return row
