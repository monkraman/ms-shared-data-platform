"""Write-back queue and export files for SAP and Trace One (tenant RLS, B8 T28).

Snowflake stays read-only (no SQL UPDATE or write-back export). Approved corrections and vendor
answers whose home system is ``sap`` or ``trace_one`` join ``writeback_items``; exporting marks
them ``sent``, and the next sync reconciles them to ``confirmed`` or ``still_old``.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.errors import ProblemError

WRITABLE_SYSTEMS = {"sap", "trace_one"}


class WritebackItem(UUIDPrimaryKey, Timestamps, Base):
    """One field correction queued for write-back to SAP or Trace One (tenant RLS)."""

    __tablename__ = "writeback_items"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rid: Mapped[str] = mapped_column(String(64), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    system_value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    platform_value: Mapped[str] = mapped_column(Text, nullable=False)
    why: Mapped[str] = mapped_column(Text, default="", nullable=False)
    system: Mapped[str] = mapped_column(String(32), nullable=False)  # sap | trace_one
    status: Mapped[str] = mapped_column(
        String(24), default="accepted", nullable=False
    )  # accepted|sent|still_old|confirmed
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


def serialize_writeback(w: WritebackItem) -> dict[str, Any]:
    return {
        "id": str(w.id),
        "rid": w.rid,
        "sku": w.sku,
        "field": w.field,
        "system_value": w.system_value,
        "platform_value": w.platform_value,
        "why": w.why,
        "system": w.system,
        "status": w.status,
        "sent_at": w.sent_at.isoformat() if w.sent_at else None,
        "confirmed_at": w.confirmed_at.isoformat() if w.confirmed_at else None,
    }


def export_csv(items: list[WritebackItem], system: str) -> str:
    """Build the upload CSV for ``sap`` or ``trace_one``; refuses ``snowflake`` (read-only)."""
    sys_key = system.lower().replace("-", "_")
    if sys_key == "snowflake":
        raise ProblemError(
            422,
            "No write-back export or SQL UPDATE is supported for Snowflake.",
            title="Snowflake is read-only",
        )
    if sys_key not in WRITABLE_SYSTEMS:
        raise ProblemError(422, f"Unknown write-back system: {system}.", title="Unsupported write-back system")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    if sys_key == "sap":
        w.writerow(["material_number", "sku", "field", "old_value", "new_value", "why"])
    else:
        w.writerow(["component_id", "sku", "field", "current_value", "new_value", "why"])
    now = datetime.now(UTC)
    for item in items:
        if item.system == sys_key and item.status in ("accepted", "still_old"):
            w.writerow([item.rid, item.sku, item.field, item.system_value, item.platform_value, item.why])
            item.status = "sent"
            item.sent_at = now
    return buf.getvalue()


def reconcile_on_sync(
    items: list[WritebackItem], system: str, synced_values: dict[tuple[str, str], str]
) -> dict[str, int]:
    """After a sync from ``system``, mark sent items ``confirmed`` or ``still_old``."""
    sys_key = system.lower().replace("-", "_")
    now = datetime.now(UTC)
    confirmed = still_old = 0
    for item in items:
        if item.system != sys_key or item.status != "sent":
            continue
        incoming = synced_values.get((item.rid, item.field))
        if incoming == item.platform_value:
            item.status = "confirmed"
            item.confirmed_at = now
            confirmed += 1
        else:
            item.status = "still_old"
            still_old += 1
    return {"confirmed": confirmed, "still_old": still_old}


async def list_writeback(db: AsyncSession) -> list[WritebackItem]:
    return list((await db.scalars(select(WritebackItem).order_by(WritebackItem.created_at.desc()))).all())


async def enqueue_writeback(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    *,
    rid: str,
    sku: str,
    field: str,
    system_value: str,
    platform_value: str,
    why: str,
    system: str,
) -> WritebackItem | None:
    sys_key = system.lower().replace("-", "_")
    if sys_key not in WRITABLE_SYSTEMS:
        return None
    row = WritebackItem(
        tenant_id=tenant_id,
        rid=rid,
        sku=sku,
        field=field,
        system_value=system_value,
        platform_value=platform_value,
        why=why,
        system=sys_key,
        status="accepted",
        created_by=user_id,
    )
    db.add(row)
    await db.flush()
    return row
