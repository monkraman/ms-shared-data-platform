"""Screen 3: the data point dictionary, and the field catalogue screens use for labels."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from pydantic import Field as PydanticField
from sqlalchemy import select

from app.catalog import catalogue, reference
from app.catalog.models import DataPoint, Field
from app.core.audit import record_audit
from app.core.auth import CurrentPrincipal, PlatformDB, Principal, require_permission
from app.core.errors import ProblemError, invalid_field
from app.core.permissions import Perm
from app.platform.reference import COUNTRIES, COUNTRY_CODES

router = APIRouter(tags=["Data points"])

SourceId = Literal["erp", "supplier", "plm", "man"]
OutputId = Literal["rep", "fee", "doc", "lab", "evid", "dpp"]
FieldType = Literal["Number", "Code", "Yes/No", "Date", "URL", "List", "Text", "Email"]
_DP_CODE_RE = re.compile(r"^DP\d{2,3}$")
_FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_RANGE_RE = re.compile(r"\s*(-?\d+(?:\.\d+)?)\s*[–-]\s*(-?\d+(?:\.\d+)?)\s*")

DataPointReader = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_DATAPOINTS_READ))]
DataPointManager = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_DATAPOINTS_MANAGE))]


class DataPointOut(BaseModel):
    code: str
    name: str
    description: str
    source: SourceId
    system_field: str | None
    outputs: list[OutputId]
    countries: list[str]
    applies_from: str | None
    active: bool = True


class DataPointCreate(BaseModel):
    code: str = PydanticField(..., min_length=4, max_length=8)
    name: str = PydanticField(..., min_length=1, max_length=255)
    description: str = ""
    source: SourceId
    system_field: str | None = PydanticField(default=None, max_length=255)
    outputs: list[OutputId] = PydanticField(default_factory=list)
    countries: list[str] = PydanticField(default_factory=list)
    applies_from: str | None = PydanticField(default=None, max_length=32)


class DataPointPatch(BaseModel):
    name: str | None = PydanticField(default=None, min_length=1, max_length=255)
    description: str | None = None
    source: SourceId | None = None
    system_field: str | None = PydanticField(default=None, max_length=255)
    outputs: list[OutputId] | None = None
    countries: list[str] | None = None
    applies_from: str | None = PydanticField(default=None, max_length=32)
    active: bool | None = None


class OutputInfo(BaseModel):
    name: str
    regulation: str


class CountryOut(BaseModel):
    code: str
    name: str
    eu: bool


class DataPointDictionary(BaseModel):
    data_points: list[DataPointOut]
    sources: dict[SourceId, str]
    outputs: dict[OutputId, OutputInfo]
    countries: list[CountryOut]


class FieldInfo(BaseModel):
    label: str
    dp: str | None
    level: str
    type: str
    allowed: str | None


class FieldAdminOut(FieldInfo):
    key: str
    active: bool


# Where a field lives; product and component screens edit only their own levels.
FIELD_LEVELS = ("Product", "Passport", "Component", "Sales", "Market", "Company")


def _level(raw: str) -> str:
    """The canonical level name, whatever its case; refuse levels no screen knows."""
    found = next((lv for lv in FIELD_LEVELS if lv.lower() == raw.strip().lower()), None)
    if found is None:
        raise invalid_field("level", f"Choose one of {', '.join(FIELD_LEVELS)}.")
    return found


class FieldCreate(BaseModel):
    key: str = PydanticField(..., min_length=2, max_length=64)
    label: str = PydanticField(..., min_length=1, max_length=255)
    dp: str | None = PydanticField(default=None, max_length=8)
    level: str = PydanticField(..., min_length=1, max_length=32)
    type: FieldType
    allowed: str | None = None


class FieldPatch(BaseModel):
    label: str | None = PydanticField(default=None, min_length=1, max_length=255)
    dp: str | None = PydanticField(default=None, max_length=8)
    level: str | None = PydanticField(default=None, min_length=1, max_length=32)
    type: FieldType | None = None
    allowed: str | None = None
    active: bool | None = None


def _dp_out(d: DataPoint) -> DataPointOut:
    return DataPointOut(
        code=d.code,
        name=d.name,
        description=d.description,
        source=d.source,
        system_field=d.system_field,
        outputs=list(d.outputs),
        countries=list(d.countries),
        applies_from=d.applies_from,
        active=d.active,
    )


def _field_out(f: Field) -> FieldAdminOut:
    return FieldAdminOut(
        key=f.key,
        label=f.label,
        dp=f.dp,
        level=f.level,
        type=f.type,
        allowed=f.allowed,
        active=f.active,
    )


def _validate_allowed(allowed: str | None) -> None:
    if not allowed:
        return
    if m := _RANGE_RE.fullmatch(allowed):
        lo, hi = float(m[1]), float(m[2])
        if lo >= hi:
            raise invalid_field("allowed", "Range minimum must be less than maximum.")


@router.get("/admin/data-points", response_model=DataPointDictionary, summary="Data point dictionary")
async def get_dictionary(_: DataPointReader, db: PlatformDB) -> DataPointDictionary:
    rows = (await db.scalars(select(DataPoint).order_by(DataPoint.code))).all()
    ref = reference.dictionary()
    return DataPointDictionary(
        data_points=[_dp_out(d) for d in rows],
        sources=ref["sources"],
        outputs=ref["outputs"],
        countries=COUNTRIES,
    )


@router.post(
    "/admin/data-points",
    response_model=DataPointOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a data point",
    responses={409: {"description": "Data point code already exists"}, 422: {"description": "Validation error"}},
)
async def create_data_point(payload: DataPointCreate, principal: DataPointManager, db: PlatformDB) -> DataPointOut:
    if not _DP_CODE_RE.fullmatch(payload.code):
        raise invalid_field("code", "Code must match DP00 or DP000.")
    if any(c not in COUNTRY_CODES for c in payload.countries):
        raise invalid_field("countries", "Choose a supported country.")
    if await db.get(DataPoint, payload.code) is not None:
        raise ProblemError(409, f"Data point {payload.code} already exists.")
    point = DataPoint(
        code=payload.code,
        name=payload.name.strip(),
        description=payload.description.strip(),
        source=payload.source,
        system_field=payload.system_field,
        outputs=list(payload.outputs),
        countries=list(payload.countries),
        applies_from=payload.applies_from,
        active=True,
    )
    db.add(point)
    await db.flush()
    out = _dp_out(point)
    await record_audit(
        db,
        principal=principal,
        action="data_point.created",
        entity_type="data_point",
        entity_id=point.code,
        after=out.model_dump(),
    )
    await catalogue.refresh(db)
    return out


@router.patch(
    "/admin/data-points/{code}",
    response_model=DataPointOut,
    summary="Update or retire a data point",
    responses={404: {"description": "Data point not found"}, 422: {"description": "Validation error"}},
)
async def update_data_point(
    code: str, payload: DataPointPatch, principal: DataPointManager, db: PlatformDB
) -> DataPointOut:
    point = await db.get(DataPoint, code)
    if point is None:
        raise ProblemError(404, "Data point not found.")
    data = payload.model_dump(exclude_unset=True)
    if "countries" in data and data["countries"] is not None and any(c not in COUNTRY_CODES for c in data["countries"]):
        raise invalid_field("countries", "Choose a supported country.")
    before = _dp_out(point).model_dump()
    for key, value in data.items():
        if key == "name" and value is not None:
            point.name = value.strip()
        elif key == "description" and value is not None:
            point.description = value.strip()
        elif key in ("system_field", "applies_from") or value is not None:
            setattr(point, key, value)
    await db.flush()
    out = _dp_out(point)
    await record_audit(
        db,
        principal=principal,
        action="data_point.updated",
        entity_type="data_point",
        entity_id=point.code,
        before=before,
        after=out.model_dump(),
    )
    await catalogue.refresh(db)
    return out


@router.get("/admin/fields", response_model=list[FieldAdminOut], summary="Field catalogue (admin)")
async def list_fields_admin(
    _: DataPointReader,
    db: PlatformDB,
    dp: str | None = None,
    level: str | None = None,
    active: bool | None = None,
) -> list[FieldAdminOut]:
    stmt = select(Field).order_by(Field.key)
    if dp is not None:
        stmt = stmt.where(Field.dp == dp)
    if level is not None:
        stmt = stmt.where(Field.level == level)
    if active is not None:
        stmt = stmt.where(Field.active.is_(active))
    rows = (await db.scalars(stmt)).all()
    return [_field_out(f) for f in rows]


@router.post(
    "/admin/fields",
    response_model=FieldAdminOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a field",
    responses={409: {"description": "Field key already exists"}, 422: {"description": "Validation error"}},
)
async def create_field(payload: FieldCreate, principal: DataPointManager, db: PlatformDB) -> FieldAdminOut:
    if not _FIELD_KEY_RE.fullmatch(payload.key):
        raise invalid_field("key", "Key must match ^[a-z][a-z0-9_]{1,63}$.")
    if await db.get(Field, payload.key) is not None:
        raise ProblemError(409, f"Field {payload.key} already exists.")
    if payload.dp is not None and await db.get(DataPoint, payload.dp) is None:
        raise invalid_field("dp", "Choose an existing data point.")
    _validate_allowed(payload.allowed)
    field = Field(
        key=payload.key,
        label=payload.label.strip(),
        dp=payload.dp,
        level=_level(payload.level),
        type=payload.type,
        allowed=payload.allowed,
        active=True,
    )
    db.add(field)
    await db.flush()
    out = _field_out(field)
    await record_audit(
        db,
        principal=principal,
        action="field.created",
        entity_type="field",
        entity_id=field.key,
        after=out.model_dump(),
    )
    await catalogue.refresh(db)
    return out


@router.patch(
    "/admin/fields/{key}",
    response_model=FieldAdminOut,
    summary="Update or retire a field",
    responses={404: {"description": "Field not found"}, 422: {"description": "Validation error"}},
)
async def update_field(key: str, payload: FieldPatch, principal: DataPointManager, db: PlatformDB) -> FieldAdminOut:
    field = await db.get(Field, key)
    if field is None:
        raise ProblemError(404, "Field not found.")
    data = payload.model_dump(exclude_unset=True)
    if "dp" in data and data["dp"] is not None and await db.get(DataPoint, data["dp"]) is None:
        raise invalid_field("dp", "Choose an existing data point.")
    if "allowed" in data:
        _validate_allowed(data["allowed"])
    if data.get("level") is not None:
        data["level"] = _level(data["level"])
    before = _field_out(field).model_dump()
    for attr, value in data.items():
        if attr in ("label", "level") and value is not None:
            setattr(field, attr, value.strip())
        elif attr in ("dp", "allowed") or value is not None:
            setattr(field, attr, value)
    await db.flush()
    out = _field_out(field)
    await record_audit(
        db,
        principal=principal,
        action="field.updated",
        entity_type="field",
        entity_id=field.key,
        before=before,
        after=out.model_dump(),
    )
    await catalogue.refresh(db)
    return out


@router.get("/reference/fields", response_model=dict[str, FieldInfo], summary="Field catalogue")
async def get_fields(_: CurrentPrincipal) -> dict[str, Any]:
    return reference.fields()
