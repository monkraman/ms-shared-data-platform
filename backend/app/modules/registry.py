"""The regime registry in the database: regimes, their dated rate sets and FX rates (platform data, the same
for every workspace; platform admins maintain it). Seeded from ``seeds/regimes/regimes.json`` by
``python -m app.seed regimes``. ``load()`` gives the registry the fee engine (``fees.py``) works with.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import Date, Float, ForeignKey, Integer, String, Text, delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.modules import fees


class RegimeRow(Timestamps, Base):
    __tablename__ = "regimes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # epr-uk
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[str] = mapped_column(String(8), nullable=False)
    module: Mapped[str] = mapped_column(String(8), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)  # a calculator in fees.CALCULATORS
    unit: Mapped[str] = mapped_column(String(8), nullable=False)  # tonne | kg
    rating: Mapped[str] = mapped_column(String(8), nullable=False)  # uk | uk27 | dk
    charges: Mapped[str] = mapped_column(String(16), nullable=False)  # household | all
    source: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class RegimeRateSet(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "regime_rate_sets"

    regime_id: Mapped[str] = mapped_column(String(32), ForeignKey("regimes.id", ondelete="CASCADE"), index=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rates: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    modulation: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    rating: Mapped[str | None] = mapped_column(String(8))


class FxRate(Base):
    __tablename__ = "fx_rates"

    on: Mapped[date] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    per_eur: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(Text, default="", nullable=False)


async def load(db: AsyncSession) -> fees.Registry:
    """The registry as stored, with the latest FX rates."""
    regimes = (await db.scalars(select(RegimeRow).order_by(RegimeRow.sort, RegimeRow.id))).all()
    sets = (await db.scalars(select(RegimeRateSet).order_by(RegimeRateSet.valid_from))).all()
    latest = await db.scalar(select(FxRate.on).order_by(FxRate.on.desc()).limit(1))
    fx_rows = (await db.scalars(select(FxRate).where(FxRate.on == latest))).all() if latest else []
    by_regime: dict[str, list[fees.RateSet]] = {}
    for s in sets:
        by_regime.setdefault(s.regime_id, []).append(
            fees.RateSet(
                valid_from=s.valid_from,
                valid_to=s.valid_to,
                status=s.status,
                note=s.note,
                rates=s.rates,
                modulation=s.modulation,
                rating=s.rating,
            )
        )
    return fees.Registry(
        regimes=[
            fees.Regime(
                id=r.id,
                name=r.name,
                country=r.country,
                module=r.module,
                currency=r.currency,
                kind=r.kind,
                unit=r.unit,
                rating=r.rating,
                charges=r.charges,
                source=r.source,
                rate_sets=by_regime.get(r.id, []),
            )
            for r in regimes
        ],
        fx={f.currency: f.per_eur for f in fx_rows},
        fx_date=latest,
    )


async def load_or_default(db: AsyncSession) -> fees.Registry:
    """The stored registry, or the seed file's when the tables are still empty (a fresh database)."""
    loaded = await load(db)
    if loaded.regimes:
        return loaded
    from app.modules import epr  # epr imports this module's neighbours; import late to avoid a cycle

    return epr.default_registry()


async def store(db: AsyncSession, data: dict[str, Any]) -> dict[str, int]:
    """Load the seed file's regimes, rate sets and FX rates. Safe to run again: each regime's rate sets and
    the FX rates of that date are replaced."""
    for i, r in enumerate(data["regimes"]):
        row = await db.get(RegimeRow, r["id"])
        if row is None:
            row = RegimeRow(id=r["id"])
            db.add(row)
        for k in ("name", "country", "module", "currency", "kind", "unit", "rating", "charges"):
            setattr(row, k, r[k])
        row.source, row.sort = r.get("source", ""), i
        await db.flush()
        await db.execute(delete(RegimeRateSet).where(RegimeRateSet.regime_id == r["id"]))
        for s in r["rate_sets"]:
            db.add(
                RegimeRateSet(
                    id=uuid.uuid4(),
                    regime_id=r["id"],
                    valid_from=date.fromisoformat(s["valid_from"]),
                    valid_to=date.fromisoformat(s["valid_to"]) if s.get("valid_to") else None,
                    status=s["status"],
                    note=s.get("note", ""),
                    rates=s["rates"],
                    modulation=s.get("modulation"),
                    rating=s.get("rating"),
                )
            )
    fx = data["fx"]
    on = date.fromisoformat(fx["date"])
    await db.execute(delete(FxRate).where(FxRate.on == on))
    for cur, v in fx["per_eur"].items():
        db.add(FxRate(on=on, currency=cur, per_eur=v, source=fx.get("source", "")))
    await db.flush()
    return {"regimes": len(data["regimes"]), "rate_sets": sum(len(r["rate_sets"]) for r in data["regimes"])}
