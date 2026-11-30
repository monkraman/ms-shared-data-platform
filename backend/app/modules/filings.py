"""Compliance filings table and submission service (tenant RLS, B6 T24)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey


class Filing(UUIDPrimaryKey, Timestamps, Base):
    """A submitted or draft compliance filing (tenant RLS)."""

    __tablename__ = "filings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    obligation_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("obligations.id", ondelete="SET NULL"), nullable=True
    )
    period: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    file_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("files.id", ondelete="SET NULL"), nullable=True)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_by_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    receipt: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    invoice: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)  # draft | submitted | accepted
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)


def serialize_filing(f: Filing) -> dict[str, Any]:
    return {
        "id": str(f.id),
        "obligation_id": f.obligation_id,
        "period": f.period,
        "title": f.title,
        "due_date": f.due_date.isoformat() if f.due_date else None,
        "file_id": str(f.file_id) if f.file_id else None,
        "submitted_by": str(f.submitted_by) if f.submitted_by else None,
        "submitted_by_name": f.submitted_by_name,
        "submitted_at": f.submitted_at.isoformat() if f.submitted_at else None,
        "receipt": f.receipt,
        "invoice": f.invoice,
        "status": f.status,
        "note": f.note,
    }


async def list_filings(db: AsyncSession) -> list[Filing]:
    return list(
        (await db.scalars(select(Filing).order_by(Filing.due_date.desc().nullslast(), Filing.created_at.desc()))).all()
    )


async def submit_filing(
    db: AsyncSession,
    filing: Filing,
    user_id: uuid.UUID,
    user_name: str,
    *,
    receipt: str = "",
    invoice: str = "",
    file_id: uuid.UUID | None = None,
    note: str = "",
) -> Filing:
    filing.status = "submitted"
    filing.submitted_by = user_id
    filing.submitted_by_name = user_name
    filing.submitted_at = datetime.now(UTC)
    if receipt:
        filing.receipt = receipt
    if invoice:
        filing.invoice = invoice
    if file_id is not None:
        filing.file_id = file_id
    if note:
        filing.note = note
    await db.flush()
    return filing
