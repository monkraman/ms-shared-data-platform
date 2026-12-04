"""Platform admin for obligations and horizon milestones (P0-5).

Both are platform data, the same for every workspace: an obligation says what is filed, to whom and by which
rule (each workspace schedules its own dates); a milestone says when a regulation's data becomes due. Neither
is deleted: an obligation stays because workspaces point at it, a milestone is turned off instead.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.catalog.models import DataPoint
from app.core.audit import record_audit
from app.core.auth import PlatformDB, Principal, require_permission
from app.core.errors import ProblemError, invalid_field
from app.core.permissions import MODULES, Perm
from app.modules.models import HorizonMilestone
from app.modules.obligations import Obligation

router = APIRouter(tags=["Obligations and horizon admin"])

HorizonManager = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_REGIMES_MANAGE))]

ObligationKind = Literal["filing", "data", "rule", "review"]
_ID = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$"


class ObligationOut(BaseModel):
    id: str
    regime: str
    kind: str
    title: str
    to_whom: str
    deadline_rule: str
    route: str
    needs: list[str]


class ObligationCreate(BaseModel):
    id: str = Field(..., pattern=_ID, examples=["O19"])
    regime: str = Field(..., min_length=1, max_length=16, examples=["EPR UK"])
    kind: ObligationKind
    title: str = Field(..., min_length=1, max_length=255)
    to_whom: str = Field(default="", max_length=120)
    deadline_rule: str = Field(default="", max_length=120)
    route: str = Field(default="", max_length=120, description="Screen the obligation opens, e.g. /compliance/uk")
    needs: list[str] = Field(default_factory=list, description="Issue or data point ids that must be clear first")


class ObligationPatch(BaseModel):
    regime: str | None = Field(default=None, min_length=1, max_length=16)
    kind: ObligationKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    to_whom: str | None = Field(default=None, max_length=120)
    deadline_rule: str | None = Field(default=None, max_length=120)
    route: str | None = Field(default=None, max_length=120)
    needs: list[str] | None = None


class MilestoneOut(BaseModel):
    id: str
    date: dt.date
    title: str
    regulation: str
    module: str
    countries: list[str]
    data_points: list[str] | None
    dp_applies_from: str | None
    note: str
    active: bool


class MilestoneCreate(BaseModel):
    id: str = Field(..., pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=48, examples=["ppwr-2030"])
    date: dt.date
    title: str = Field(..., min_length=1, max_length=255)
    regulation: str = Field(default="", max_length=32)
    module: str
    countries: list[str] = Field(..., min_length=1, examples=[["EU"]])
    data_points: list[str] | None = Field(default=None, description="Data point codes; or give dp_applies_from")
    dp_applies_from: str | None = Field(default=None, max_length=32, description="Dictionary date, e.g. 12 Aug 2026")
    note: str = ""


class MilestonePatch(BaseModel):
    date: dt.date | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    regulation: str | None = Field(default=None, max_length=32)
    module: str | None = None
    countries: list[str] | None = Field(default=None, min_length=1)
    data_points: list[str] | None = None
    dp_applies_from: str | None = Field(default=None, max_length=32)
    note: str | None = None
    active: bool | None = None


def _ob_out(o: Obligation) -> ObligationOut:
    return ObligationOut(
        id=o.id,
        regime=o.regime,
        kind=o.kind,
        title=o.title,
        to_whom=o.to_whom,
        deadline_rule=o.deadline_rule,
        route=o.route,
        needs=list(o.needs or []),
    )


def _ms_out(m: HorizonMilestone) -> MilestoneOut:
    return MilestoneOut(
        id=m.id,
        date=m.date,
        title=m.title,
        regulation=m.regulation,
        module=m.module,
        countries=list(m.countries or []),
        data_points=list(m.data_points) if m.data_points is not None else None,
        dp_applies_from=m.dp_applies_from,
        note=m.note,
        active=m.active,
    )


async def _check_milestone(db: PlatformDB, module: str, countries: list[str], data_points: list[str] | None) -> None:
    if module not in MODULES:
        raise invalid_field("module", f"Choose one of {', '.join(MODULES)}.")
    if any(not c.strip() or len(c) > 8 for c in countries):
        raise invalid_field("countries", "Use country codes such as UK, DK, EU or US-CA.")
    if data_points:
        known = set((await db.scalars(select(DataPoint.code).where(DataPoint.code.in_(data_points)))).all())
        missing = sorted(set(data_points) - known)
        if missing:
            raise invalid_field("data_points", f"Unknown data points: {', '.join(missing)}.")


# ── Obligations ──────────────────────────────────────────────────────────────
@router.get("/admin/obligations", response_model=list[ObligationOut], summary="Obligation library")
async def list_obligations(_: HorizonManager, db: PlatformDB) -> list[ObligationOut]:
    return [_ob_out(o) for o in (await db.scalars(select(Obligation).order_by(Obligation.id))).all()]


@router.post(
    "/admin/obligations",
    response_model=ObligationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an obligation",
    responses={409: {"description": "Obligation already exists"}},
)
async def create_obligation(payload: ObligationCreate, principal: HorizonManager, db: PlatformDB) -> ObligationOut:
    if await db.get(Obligation, payload.id) is not None:
        raise ProblemError(409, f"Obligation {payload.id} already exists.")
    row = Obligation(**payload.model_dump())
    db.add(row)
    await db.flush()
    await record_audit(
        db, principal=principal, action="obligation.created", entity_type="obligation", entity_id=row.id, after=payload
    )
    return _ob_out(row)


@router.patch(
    "/admin/obligations/{obligation_id}",
    response_model=ObligationOut,
    summary="Change an obligation",
    responses={404: {"description": "Obligation not found"}},
)
async def update_obligation(
    obligation_id: str, payload: ObligationPatch, principal: HorizonManager, db: PlatformDB
) -> ObligationOut:
    row = await db.get(Obligation, obligation_id)
    if row is None:
        raise ProblemError(404, "Obligation not found.")
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    before = _ob_out(row).model_dump()
    for k, v in data.items():
        setattr(row, k, v)
    await db.flush()
    out = _ob_out(row)
    await record_audit(
        db,
        principal=principal,
        action="obligation.updated",
        entity_type="obligation",
        entity_id=row.id,
        before=before,
        after=out.model_dump(),
    )
    return out


# ── Horizon milestones ───────────────────────────────────────────────────────
@router.get("/admin/horizon-milestones", response_model=list[MilestoneOut], summary="Horizon milestones")
async def list_milestones(_: HorizonManager, db: PlatformDB) -> list[MilestoneOut]:
    rows = (await db.scalars(select(HorizonMilestone).order_by(HorizonMilestone.date, HorizonMilestone.sort))).all()
    return [_ms_out(m) for m in rows]


@router.post(
    "/admin/horizon-milestones",
    response_model=MilestoneOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a horizon milestone",
    responses={409: {"description": "Milestone already exists"}, 422: {"description": "Validation error"}},
)
async def create_milestone(payload: MilestoneCreate, principal: HorizonManager, db: PlatformDB) -> MilestoneOut:
    if await db.get(HorizonMilestone, payload.id) is not None:
        raise ProblemError(409, f"Milestone {payload.id} already exists.")
    if not payload.data_points and not (payload.dp_applies_from or "").strip():
        raise invalid_field("data_points", "List its data points, or give the dictionary date they apply from.")
    await _check_milestone(db, payload.module, payload.countries, payload.data_points)
    row = HorizonMilestone(**payload.model_dump(), active=True)
    db.add(row)
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="horizon.milestone_created",
        entity_type="horizon_milestone",
        entity_id=row.id,
        after=payload,
    )
    return _ms_out(row)


@router.patch(
    "/admin/horizon-milestones/{milestone_id}",
    response_model=MilestoneOut,
    summary="Change or turn off a horizon milestone",
    responses={404: {"description": "Milestone not found"}},
)
async def update_milestone(
    milestone_id: str, payload: MilestonePatch, principal: HorizonManager, db: PlatformDB
) -> MilestoneOut:
    row = await db.get(HorizonMilestone, milestone_id)
    if row is None:
        raise ProblemError(404, "Milestone not found.")
    data = payload.model_dump(exclude_unset=True)
    for k in ("date", "title", "module", "countries", "active", "regulation", "note"):
        if k in data and data[k] is None:
            data.pop(k)
    await _check_milestone(
        db, data.get("module", row.module), data.get("countries", row.countries), data.get("data_points")
    )
    before = _ms_out(row).model_dump()
    for k, v in data.items():
        setattr(row, k, v)
    if not row.data_points and not (row.dp_applies_from or "").strip():
        raise invalid_field("data_points", "List its data points, or give the dictionary date they apply from.")
    await db.flush()
    out = _ms_out(row)
    await record_audit(
        db,
        principal=principal,
        action="horizon.milestone_updated",
        entity_type="horizon_milestone",
        entity_id=row.id,
        before=before,
        after=out.model_dump(),
    )
    return out
