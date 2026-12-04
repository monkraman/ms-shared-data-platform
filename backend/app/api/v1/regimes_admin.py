"""Platform admin for the regime registry: regimes, their dated rate sets and FX rates (P0-4).

The registry is platform data, the same for every workspace. A rate set is never edited once added: a new
period gets a new rate set, and the open one before it is closed on the new one's start date, so a past
filing keeps the rates it used.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.core.audit import record_audit
from app.core.auth import PlatformDB, Principal, require_permission
from app.core.errors import ProblemError, invalid_field
from app.core.permissions import Perm
from app.modules import fees
from app.modules.registry import FxRate, RegimeRateSet, RegimeRow

router = APIRouter(tags=["Regimes admin"])

RegimeManager = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_REGIMES_MANAGE))]

RateStatus = Literal["published", "illustrative", "indicative", "placeholder"]
Ratings = ("Green", "Amber", "Red", "")


class RateSetOut(BaseModel):
    id: uuid.UUID
    valid_from: date
    valid_to: date | None
    status: str
    note: str
    rates: dict[str, dict[str, float]]
    modulation: dict[str, float] | None
    rating: str | None


class RegimeOut(BaseModel):
    id: str
    name: str
    country: str
    module: str
    currency: str
    kind: str
    unit: str
    rating: str
    charges: str
    source: str
    sort: int
    rate_sets: list[RateSetOut]


class RegimeCreate(BaseModel):
    id: str = Field(..., pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", min_length=2, max_length=32, examples=["epr-fr"])
    name: str = Field(..., min_length=1, max_length=120)
    country: str = Field(..., pattern=r"^[A-Z]{2}$")
    module: Literal["EPR"] = "EPR"
    currency: str = Field(..., pattern=r"^[A-Z]{3}$")
    kind: str = Field(..., description="A fee calculator: " + ", ".join(fees.CALCULATORS))
    unit: Literal["tonne", "kg"]
    rating: str = Field(..., description="Rating used: " + ", ".join(fees.RATING_FIELD))
    charges: Literal["household", "all"]
    source: str = ""
    sort: int = 0


class RegimePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    source: str | None = None
    sort: int | None = None


class RateSetCreate(BaseModel):
    valid_from: date
    status: RateStatus
    note: str = ""
    rates: dict[str, dict[str, float]] = Field(
        ...,
        description='Material → rating ("Green", "Amber", "Red", or "" when not rated) → rate per unit.',
        examples=[{"Plastic": {"Green": 415, "Amber": 455, "Red": 545}, "Other": {"": 300}}],
    )
    modulation: dict[str, float] | None = Field(
        default=None, description="Rating → share added to the base rate (modulated regimes)."
    )
    rating: str | None = Field(default=None, description="Overrides the regime's rating for this period.")


class FxIn(BaseModel):
    on: date
    per_eur: dict[str, float] = Field(..., examples=[{"EUR": 1, "GBP": 0.86, "DKK": 7.46}])
    source: str = ""


class FxOut(BaseModel):
    on: date | None
    per_eur: dict[str, float]
    source: str


def _set_out(s: RegimeRateSet) -> RateSetOut:
    return RateSetOut(
        id=s.id,
        valid_from=s.valid_from,
        valid_to=s.valid_to,
        status=s.status,
        note=s.note,
        rates=s.rates,
        modulation=s.modulation,
        rating=s.rating,
    )


async def _regime_out(db: PlatformDB, r: RegimeRow) -> RegimeOut:
    sets = (
        await db.scalars(
            select(RegimeRateSet).where(RegimeRateSet.regime_id == r.id).order_by(RegimeRateSet.valid_from)
        )
    ).all()
    return RegimeOut(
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
        sort=r.sort,
        rate_sets=[_set_out(s) for s in sets],
    )


def _check_rates(rates: dict[str, dict[str, float]], modulation: dict[str, float] | None, rating: str | None) -> None:
    if not rates:
        raise invalid_field("rates", "Give at least one material's rate.")
    for material, by_rating in rates.items():
        if not material.strip() or not by_rating:
            raise invalid_field("rates", "Each material needs a name and at least one rate.")
        for key, rate in by_rating.items():
            if key not in Ratings:
                raise invalid_field("rates", f"{material}: rating must be Green, Amber, Red or empty, not {key!r}.")
            if rate < 0:
                raise invalid_field("rates", f"{material}: rates cannot be negative.")
    if modulation and any(k not in Ratings for k in modulation):
        raise invalid_field("modulation", "Modulation keys must be Green, Amber or Red.")
    if rating is not None and rating not in fees.RATING_FIELD:
        raise invalid_field("rating", f"Choose one of {', '.join(fees.RATING_FIELD)}.")


@router.get("/admin/regimes", response_model=list[RegimeOut], summary="Regimes with their rate sets")
async def list_regimes(_: RegimeManager, db: PlatformDB) -> list[RegimeOut]:
    rows = (await db.scalars(select(RegimeRow).order_by(RegimeRow.sort, RegimeRow.id))).all()
    return [await _regime_out(db, r) for r in rows]


@router.post(
    "/admin/regimes",
    response_model=RegimeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a regime",
    responses={409: {"description": "Regime already exists"}, 422: {"description": "Validation error"}},
)
async def create_regime(payload: RegimeCreate, principal: RegimeManager, db: PlatformDB) -> RegimeOut:
    if payload.kind not in fees.CALCULATORS:
        raise invalid_field("kind", f"Choose one of {', '.join(fees.CALCULATORS)}.")
    if payload.rating not in fees.RATING_FIELD:
        raise invalid_field("rating", f"Choose one of {', '.join(fees.RATING_FIELD)}.")
    if await db.get(RegimeRow, payload.id) is not None:
        raise ProblemError(409, f"Regime {payload.id} already exists.")
    row = RegimeRow(**payload.model_dump())
    db.add(row)
    await db.flush()
    out = await _regime_out(db, row)
    await record_audit(
        db, principal=principal, action="regime.created", entity_type="regime", entity_id=row.id, after=payload
    )
    return out


@router.patch(
    "/admin/regimes/{regime_id}",
    response_model=RegimeOut,
    summary="Rename a regime or change its source, currency or order",
    responses={404: {"description": "Regime not found"}},
)
async def update_regime(regime_id: str, payload: RegimePatch, principal: RegimeManager, db: PlatformDB) -> RegimeOut:
    row = await db.get(RegimeRow, regime_id)
    if row is None:
        raise ProblemError(404, "Regime not found.")
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    before = {k: getattr(row, k) for k in data}
    for k, v in data.items():
        setattr(row, k, v)
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="regime.updated",
        entity_type="regime",
        entity_id=row.id,
        before=before,
        after=data,
    )
    return await _regime_out(db, row)


@router.post(
    "/admin/regimes/{regime_id}/rate-sets",
    response_model=RegimeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add rates for a new period",
    description="Adds a rate set from `valid_from`. The open rate set before it is closed on that date; "
    "rate sets already added are never changed otherwise. A start on or before the latest set's start is refused.",
    responses={404: {"description": "Regime not found"}, 409: {"description": "Overlaps an existing period"}},
)
async def add_rate_set(regime_id: str, payload: RateSetCreate, principal: RegimeManager, db: PlatformDB) -> RegimeOut:
    row = await db.get(RegimeRow, regime_id)
    if row is None:
        raise ProblemError(404, "Regime not found.")
    _check_rates(payload.rates, payload.modulation, payload.rating)
    sets = (
        await db.scalars(
            select(RegimeRateSet).where(RegimeRateSet.regime_id == regime_id).order_by(RegimeRateSet.valid_from)
        )
    ).all()
    if sets and payload.valid_from <= sets[-1].valid_from:
        raise ProblemError(
            409,
            f"Rates from {payload.valid_from} overlap the period that starts {sets[-1].valid_from}. "
            "Add rates for a later start date.",
            title="Overlapping period",
        )
    closed = None
    if sets and (sets[-1].valid_to is None or sets[-1].valid_to > payload.valid_from):
        closed = {"id": sets[-1].id, "valid_to_before": sets[-1].valid_to}
        sets[-1].valid_to = payload.valid_from
    new = RegimeRateSet(
        id=uuid.uuid4(),
        regime_id=regime_id,
        valid_from=payload.valid_from,
        valid_to=None,
        status=payload.status,
        note=payload.note,
        rates=payload.rates,
        modulation=payload.modulation,
        rating=payload.rating,
    )
    db.add(new)
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="regime.rate_set_added",
        entity_type="regime",
        entity_id=regime_id,
        before={"closed": closed} if closed else None,
        after=payload,
    )
    return await _regime_out(db, row)


@router.get("/admin/fx-rates", response_model=list[FxOut], summary="FX rates by date, newest first")
async def list_fx(_: RegimeManager, db: PlatformDB) -> list[FxOut]:
    rows = (await db.scalars(select(FxRate).order_by(FxRate.on.desc(), FxRate.currency))).all()
    by_day: dict[date, FxOut] = {}
    for r in rows:
        out = by_day.setdefault(r.on, FxOut(on=r.on, per_eur={}, source=r.source))
        out.per_eur[r.currency] = r.per_eur
    return list(by_day.values())


@router.post(
    "/admin/fx-rates",
    response_model=FxOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set the FX rates of a date",
    description="Units of each currency per 1 EUR. The newest date is what fee totals use. "
    "Posting a date again replaces that date's rates.",
)
async def set_fx(payload: FxIn, principal: RegimeManager, db: PlatformDB) -> FxOut:
    rates = {c.upper(): v for c, v in payload.per_eur.items()}
    if rates.get("EUR", 1) != 1:
        raise invalid_field("per_eur", "EUR is the base: its rate is 1.")
    rates["EUR"] = 1
    if any(len(c) != 3 or not c.isalpha() or v <= 0 for c, v in rates.items()):
        raise invalid_field("per_eur", "Use 3-letter currency codes with rates above 0.")
    if payload.on > date.today() + timedelta(days=1):
        raise invalid_field("on", "FX rates cannot be dated in the future.")
    regime_currencies = set((await db.scalars(select(RegimeRow.currency))).all())
    missing = sorted(regime_currencies - set(rates))
    if missing:
        raise invalid_field("per_eur", f"Give a rate for every regime currency; missing {', '.join(missing)}.")
    await db.execute(delete(FxRate).where(FxRate.on == payload.on))
    for cur, v in rates.items():
        db.add(FxRate(on=payload.on, currency=cur, per_eur=v, source=payload.source))
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="fx.set",
        entity_type="fx_rates",
        entity_id=payload.on.isoformat(),
        after={"per_eur": rates, "source": payload.source},
    )
    return FxOut(on=payload.on, per_eur=rates, source=payload.source)
