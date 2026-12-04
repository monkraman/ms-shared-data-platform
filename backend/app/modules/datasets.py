"""Dataset lock and frozen versions (B6 T22).

Freezes the workspace's products, partners and computed fees into a numbered ``dataset_versions``
snapshot (tenant RLS) so filings and reports (T23, T24) are reproducible.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog import client_view
from app.catalog.models import Product
from app.catalog.partners import Partner
from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.errors import ProblemError
from app.modules import fees
from app.modules.ratings import prepare


class DatasetVersion(UUIDPrimaryKey, Timestamps, Base):
    """A frozen copy of a workspace's dataset for filing (tenant RLS)."""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("tenant_id", "version", name="uq_dataset_versions_tenant_version"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    period: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    locked_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    locked_by_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    unlocked_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)


def build_snapshot(
    products: list[Product],
    partners: list[Partner],
    markets: list[str],
    reg: fees.Registry | None = None,
) -> dict[str, Any]:
    """Build a JSON-serializable frozen snapshot of the catalogue and fees."""
    cat = client_view.catalogue(products, partners, markets)
    rated = prepare(cat["skus"])
    fee_summary = fees.calculate(rated, reg, markets) if reg is not None else None
    return {
        "markets": markets,
        "catalogue": {**cat, "skus": rated},
        "fees": fee_summary,
    }


def serialize_dataset(row: DatasetVersion | None) -> dict[str, Any]:
    if row is None:
        return {"locked": False, "version": None}
    return {
        "id": str(row.id),
        "version": row.version,
        "period": row.period,
        "locked": row.locked,
        "locked_by": str(row.locked_by) if row.locked_by else None,
        "locked_by_name": row.locked_by_name,
        "locked_at": row.locked_at.isoformat(),
        "unlocked_by": str(row.unlocked_by) if row.unlocked_by else None,
        "unlocked_at": row.unlocked_at.isoformat() if row.unlocked_at else None,
        "note": row.note,
        "markets": row.snapshot.get("markets", []),
        "skus_count": len(row.snapshot.get("catalogue", {}).get("skus", [])),
    }


async def latest_dataset(db: AsyncSession) -> DatasetVersion | None:
    return await db.scalar(select(DatasetVersion).order_by(DatasetVersion.version.desc()).limit(1))


async def active_locked_dataset(db: AsyncSession) -> DatasetVersion | None:
    return await db.scalar(
        select(DatasetVersion).where(DatasetVersion.locked.is_(True)).order_by(DatasetVersion.version.desc()).limit(1)
    )


async def lock_dataset(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    user_name: str,
    *,
    period: str = "",
    note: str = "",
    snapshot: dict[str, Any],
) -> DatasetVersion:
    current = await latest_dataset(db)
    if current is not None and current.locked:
        raise ProblemError(409, f"Version {current.version} is already locked.", title="Dataset already locked")
    next_v = (current.version + 1) if current is not None else 1
    row = DatasetVersion(
        tenant_id=tenant_id,
        version=next_v,
        period=period,
        locked=True,
        locked_by=user_id,
        locked_by_name=user_name,
        locked_at=datetime.now(UTC),
        note=note,
        snapshot=snapshot,
    )
    db.add(row)
    await db.flush()
    return row


async def unlock_dataset(db: AsyncSession, user_id: uuid.UUID) -> DatasetVersion:
    current = await active_locked_dataset(db)
    if current is None:
        raise ProblemError(409, "No locked dataset version to unlock.", title="Dataset not locked")
    current.locked = False
    current.unlocked_by = user_id
    current.unlocked_at = datetime.now(UTC)
    await db.flush()
    return current
