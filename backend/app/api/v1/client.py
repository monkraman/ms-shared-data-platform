"""Traces client frontend: every screen's data, in the shapes that frontend reads.

The Traces frontend signs in with this API. Each screen can load everything it reads in one call
(``GET /client/screens/<screen>``), or piece by piece:

- ``/client/catalogue``: SKUs, components, vendors and factories (stored as products and partners).
- ``/client/reference/<section>``: platform-wide reference (fee tables, rules, data point map, ...).
- ``/client/records/<area>``: the workspace's own records (gaps, flags, obligations, recommendations, ...).
- ``/client/state/<store>``: what the frontend saved in the browser until now, saved here instead.

Records and stores are saved whole with PUT; send back the ``version`` you read and a newer save by
someone else is refused with 409 instead of being overwritten.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from enum import Enum
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import client_view
from app.catalog import service as catalog
from app.catalog.partners import Partner
from app.client import change_log, service
from app.client import setup as client_setup
from app.client.areas import (
    AREAS,
    LEGACY_STORES,
    REFERENCE,
    SCREEN_TITLES,
    STATE,
    STATE_WRITE,
    reference,
    screens,
    store_name,
)
from app.client.models import ClientRecord
from app.client.powers import POWERS, access_level, check_save
from app.core.audit import AuditEvent, record_audit
from app.core.auth import CurrentPrincipal, Principal, TenantDB, require_permission
from app.core.errors import ProblemError, invalid_field
from app.core.permissions import Perm
from app.core.storage import StoredFile, list_evidence, save_file, serialize_file, validate_upload
from app.ingestion import writeback as wb_mod
from app.modules import actions as actions_mod
from app.modules import datasets as ds_mod
from app.modules import docs as docs_mod
from app.modules import fees, horizon_risk, registry
from app.modules import filings as filings_mod
from app.modules import hotspots as hotspots_mod
from app.modules import obligations as ob_mod
from app.modules.models import ActionItem, ComplianceRisk, HorizonLeadClass, HorizonRequirement, Scenario
from app.modules.ratings import SOURCES as RATING_SOURCES
from app.modules.ratings import prepare
from app.modules.reports import dk_report, uk_rpd
from app.platform.repository import current_tenant
from app.quality import notifications as notifs
from app.quality import requests as reqs
from app.quality import standard
from app.quality.models import GapState

router = APIRouter(prefix="/client", tags=["Traces client"])
Reader = Annotated[Principal, Depends(require_permission(Perm.WORKSPACE_READ))]
CatalogueReader = Annotated[Principal, Depends(require_permission(Perm.PRODUCTS_READ))]

MAX_SAVE_BYTES = 2_000_000

ReferenceSection = Enum("ReferenceSection", {k: k for k in REFERENCE}, type=str)  # type: ignore[misc]
RecordArea = Enum("RecordArea", {k: k for k in AREAS}, type=str)  # type: ignore[misc]
StateStore = Enum("StateStore", {k.replace("-", "_"): k for k in [*STATE, *LEGACY_STORES]}, type=str)  # type: ignore[misc]


class ClientCatalogue(BaseModel):
    workspace: str = Field(description="The workspace's name.")
    markets: list[str] = Field(description="The workspace's countries (UK, DK, ...).")
    skus: list[dict[str, Any]] = Field(description="SKUs with their components, as seed.js `skus`.")
    vendors: list[dict[str, Any]] = Field(description="Suppliers, as seed.js `vendors` (V-* ids).")
    plants: list[dict[str, Any]] = Field(description="The client's own factories, as seed.js `plants`.")


class StoredRecord(BaseModel):
    stored: bool = Field(description="False when the workspace has nothing saved yet: keep the built-in data.")
    version: int | None = Field(None, description="Send it back on PUT to avoid overwriting a newer save.")
    updated_at: datetime | None = None
    data: Any = Field(None, description="The record as the frontend's data file holds it.")


class SaveRecord(BaseModel):
    data: Any = Field(description="The whole record; it replaces what is stored.")
    version: int | None = Field(None, description="The version you read; omit to save regardless.")


class Access(BaseModel):
    access_level: str = Field(description="The Traces user type: Super admin, Admin, Manager or Viewer.")
    powers: dict[str, bool] = Field(description="Each power in Traces' access.js POWERS, by key: may this user?")
    permissions: list[str] = Field(description="The backend permissions behind them.")


class FeeOptions(BaseModel):
    on: date | None = Field(None, description="Rates in force on this day; today when left out.")
    overrides: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Component id → changes: weight, material, ram, dk, recycled, household, facts. A change to "
        'recycled content or facts re-rates the pack. Calc()\'s `f1` is `{"A1": {"weight": 25.8}}`.',
    )
    growth: dict[str, float] = Field(default_factory=dict, description="SKU id → percent change in units.")
    uplift: dict[str, float] = Field(
        default_factory=dict, description="Market key (uk, dk) or regime id → percent on its rates (calc()'s ukUplift)."
    )


class ScreenData(BaseModel):
    screen: str
    title: str
    path: str = Field(description="The screen's address in the Traces frontend.")
    public: bool = Field(description="Opened from a link without signing in (vendor and client forms).")
    catalogue: ClientCatalogue | None = Field(None, description="Present when the screen reads the catalogue.")
    reference: dict[str, Any] = Field(description="Reference sections the screen reads, by name.")
    records: dict[str, StoredRecord] = Field(description="Workspace areas the screen reads, by name.")
    state: dict[str, StoredRecord] = Field(description="Saved stores the screen reads and writes, by name.")


def _out(row: ClientRecord | None) -> dict[str, Any]:
    if row is None:
        return {"stored": False, "version": None, "updated_at": None, "data": None}
    return {"stored": True, "version": row.version, "updated_at": row.updated_at, "data": row.data}


def _check_size(data: Any) -> None:
    if len(json.dumps(data, separators=(",", ":"))) > MAX_SAVE_BYTES:
        raise ProblemError(413, f"Too large to save: keep a record under {MAX_SAVE_BYTES // 1_000_000} MB.")


async def _catalogue(db: AsyncSession) -> dict[str, Any]:
    tenant = await current_tenant(db)
    markets = _markets(tenant)
    products = await catalog.all_products(db)
    partners = list((await db.scalars(select(Partner).order_by(Partner.kind, Partner.code))).all())
    return {
        "workspace": tenant.name if tenant else "",
        "markets": markets,
        **client_view.catalogue(products, partners, markets),
    }


async def _store_default(db: AsyncSession, store: str) -> Any:
    """The store as the frontend starts it, where the workspace has a record for it (its seeded setup)."""
    if store_name(store) != "main":
        return None
    setup = (await service.load(db, ["setup"])).get("setup")
    if setup is None or not isinstance(setup.data, dict) or "setupDefaults" not in setup.data:
        return None
    return {"setup": setup.data["setupDefaults"]}


async def _save(
    db: AsyncSession, principal: Principal, key: str, permission: str, body: SaveRecord, store: str | None = None
) -> dict:
    if not principal.has(permission):
        raise ProblemError(403, f"You need the {permission} permission to save this.")
    if principal.tenant_id is None:
        raise ProblemError(400, "Open a workspace first.")
    _check_size(body.data)
    if store is not None:
        stored = (await service.load(db, [key])).get(key)
        check_save(principal, store, stored.data if stored else None, body.data, await _store_default(db, store))
    row = await service.save(db, principal, principal.tenant_id, key, body.data, version=body.version)
    return _out(row)


def _markets(tenant: Any) -> list[str]:
    """The workspace's own countries; none set means no market (never another client's default)."""
    return [c.upper() for c in (tenant.countries or [])] if tenant else []


async def _company(db: AsyncSession) -> str:
    """The client's name as its own setup gives it, else the workspace's name."""
    setup = (await service.load(db, ["setup"])).get("setup")
    named = (setup.data.get("setupDefaults") or {}).get("company") if setup and isinstance(setup.data, dict) else None
    tenant = await current_tenant(db)
    return named or (tenant.name if tenant else "") or "the company"


def fill_company(data: Any, name: str) -> Any:
    """Shared reference text names no client: ``{company}`` becomes the given name."""
    text = json.dumps(data, ensure_ascii=False)
    if "{company}" not in text:
        return data
    return json.loads(text.replace("{company}", json.dumps(name, ensure_ascii=False)[1:-1]))


async def _for_workspace(db: AsyncSession, data: Any) -> Any:
    if "{company}" not in json.dumps(data, ensure_ascii=False):
        return data
    return fill_company(data, await _company(db))


# ── Catalogue ───────────────────────────────────────────────────────────────
@router.get("/catalogue", response_model=ClientCatalogue, summary="SKUs, components, vendors and factories")
async def get_catalogue(principal: CatalogueReader, db: TenantDB) -> dict[str, Any]:
    return await _catalogue(db)


# ── Reference ───────────────────────────────────────────────────────────────
@router.get(
    "/reference",
    summary="All reference sections",
    description="Platform-wide reference, the same for every workspace:\n\n"
    + "\n".join(f"- **{k}**: {v}" for k, v in REFERENCE.items()),
)
async def get_reference(principal: Reader, db: TenantDB) -> dict[str, Any]:
    return await _for_workspace(db, reference())


@router.get("/reference/{section}", summary="One reference section")
async def get_reference_section(
    section: ReferenceSection,  # type: ignore[valid-type]
    principal: Reader,
    db: TenantDB,
) -> dict[str, Any]:
    return await _for_workspace(db, reference()[section.value])


# ── Workspace records ───────────────────────────────────────────────────────
@router.get(
    "/records",
    response_model=dict[str, StoredRecord],
    summary="All of the workspace's records",
    description="\n".join(f"- **{k}**: {a.description} Saved with `{a.write}`." for k, a in AREAS.items()),
)
async def get_records(principal: Reader, db: TenantDB) -> dict[str, Any]:
    rows = await service.load(db, list(AREAS))
    return {k: _out(rows.get(k)) for k in AREAS}


@router.get("/records/{area}", response_model=StoredRecord, summary="One of the workspace's records")
async def get_record(area: RecordArea, principal: Reader, db: TenantDB) -> dict[str, Any]:  # type: ignore[valid-type]
    rows = await service.load(db, [area.value])
    return _out(rows.get(area.value))


@router.put("/records/{area}", response_model=StoredRecord, summary="Save one of the workspace's records")
async def put_record(
    area: RecordArea,  # type: ignore[valid-type]
    principal: CurrentPrincipal,
    db: TenantDB,
    body: Annotated[SaveRecord, Body()],
) -> dict[str, Any]:
    return await _save(db, principal, area.value, AREAS[area.value].write, body)


# ── Saved stores (what the browser kept until now) ──────────────────────────
@router.get(
    "/state/{store}",
    response_model=StoredRecord,
    summary="One saved store",
    description="\n".join(f"- **{k}**: {v}" for k, v in STATE.items())
    + "\n\nThe first names ("
    + ", ".join(LEGACY_STORES)
    + ") still work; use the names above.",
)
async def get_state(store: StateStore, principal: Reader, db: TenantDB) -> dict[str, Any]:  # type: ignore[valid-type]
    rows = await service.load(db, [service.state_key(store.value)])
    return _out(rows.get(service.state_key(store.value)))


@router.put("/state/{store}", response_model=StoredRecord, summary="Save one store")
async def put_state(
    store: StateStore,  # type: ignore[valid-type]
    principal: CurrentPrincipal,
    db: TenantDB,
    body: Annotated[SaveRecord, Body()],
) -> dict[str, Any]:
    return await _save(db, principal, service.state_key(store.value), STATE_WRITE, body, store=store.value)


# ── Who may do what ─────────────────────────────────────────────────────────
@router.get(
    "/access",
    response_model=Access,
    summary="The signed-in user's user type and powers",
    description="Read this instead of working the user type out from the role: the backend enforces the same "
    "powers on every save.\n\n" + "\n".join(f"- **{k}** (`{p}`): {label}" for k, (p, label) in POWERS.items()),
)
async def get_access(principal: Reader) -> dict[str, Any]:
    return {
        "access_level": access_level(principal),
        "powers": {k: principal.has(p) for k, (p, _) in POWERS.items()},
        "permissions": sorted(principal.permissions),
    }


# ── Fees and ratings (the backend's engine; replaces calc() and ratePack() in the browser) ──
FeeReader = Annotated[Principal, Depends(require_permission(Perm.COMPLIANCE_READ))]


async def _rated(db: AsyncSession) -> tuple[list[dict[str, Any]], list[str]]:
    cat = await _catalogue(db)
    return prepare(cat["skus"]), cat["markets"]


async def _registry(db: AsyncSession) -> fees.Registry:
    reg = await registry.load(db)
    if not reg.regimes or not reg.fx:
        raise ProblemError(503, "Fee rates are not loaded yet: run `python -m app.seed regimes`.")
    return reg


async def _fees(db: AsyncSession, opts: FeeOptions) -> dict[str, Any]:
    skus, markets = await _rated(db)
    return fees.calculate(
        skus,
        await _registry(db),
        markets,
        on=opts.on,
        overrides=opts.overrides,
        growth=opts.growth,
        uplift=opts.uplift,
    )


_FEES_DOC = (
    "What the frontend's `calc()` (utils/calc.js) returns, worked out by the backend for the workspace's markets: "
    "`lines` (one per component, with a part per market: `uk` {units, tonnes, rating, rate, fee}, `dk` {units, kg, "
    "rating, material, base, mod, rate, fee}, ...), the total per market in its currency (`uk` in GBP, `dk` in "
    "DKK), `bySku`, `totalGBP`, and `markets` (regime, currency, which rates and their status)."
)


@router.get("/fees", summary="Fees for the workspace (calc())", description=_FEES_DOC)
async def get_fees(principal: FeeReader, db: TenantDB, on: date | None = None) -> dict[str, Any]:
    return await _fees(db, FeeOptions(on=on))


@router.post(
    "/fees",
    summary="Fees with changes (a scenario; nothing is saved)",
    description=_FEES_DOC + " Send the changes to try, as calc()'s options.",
)
async def post_fees(principal: FeeReader, db: TenantDB, body: Annotated[FeeOptions, Body()]) -> dict[str, Any]:
    return await _fees(db, body)


@router.get(
    "/ratings",
    summary="Recyclability ratings per component (prepare())",
    description="UK RAM v1.1 (2026 data) and 2027, and the Danish Bilag 14 rating, with the rules that set each, "
    "as the frontend's `prepare()` adds them to seed.js components.",
)
async def get_ratings(principal: FeeReader, db: TenantDB) -> dict[str, Any]:
    skus, _ = await _rated(db)
    components = {
        c["id"]: {
            "sku": s["id"],
            "weight": c.get("weight"),
            "ram": c["ram"],
            "ram2027": c["ram2027"],
            "dk": c["dk"],
            "dkMaterial": c["dkMaterial"],
            "ratedBy": c["ratedBy"],
        }
        for s in skus
        for c in s["components"]
    }
    packs = {s["id"]: {"ram": s["ram"], "ram2027": s["ram2027"], "dk": s["dk"]} for s in skus}
    return {"components": components, "skus": packs, "sources": RATING_SOURCES}


@router.get(
    "/regimes",
    summary="Regimes, their rates by period and FX",
    description="The regime registry: each regime's kind, rating and dated rate sets (with their status: published, "
    "illustrative, indicative), and the FX rates used for totals.",
)
async def get_regimes(principal: FeeReader, db: TenantDB) -> dict[str, Any]:
    reg = await _registry(db)
    return {
        "regimes": [
            {
                "id": r.id,
                "name": r.name,
                "country": r.country,
                "key": r.key,
                "module": r.module,
                "currency": r.currency,
                "kind": r.kind,
                "unit": r.unit,
                "rating": r.rating,
                "charges": r.charges,
                "source": r.source,
                "rate_sets": [
                    {
                        "valid_from": s.valid_from,
                        "valid_to": s.valid_to,
                        "status": s.status,
                        "note": s.note,
                        "rates": s.rates,
                        "modulation": s.modulation,
                        "rating": s.rating,
                    }
                    for s in r.rate_sets
                ],
            }
            for r in reg.regimes
        ],
        "fx": {"date": reg.fx_date, "per_eur": reg.fx},
    }


# ── Data validation (the standard run on the stored data; replaces dpSample.js) ──
IssueReader = Annotated[Principal, Depends(require_permission(Perm.GAPS_READ))]
IssueResolver = Annotated[Principal, Depends(require_permission(Perm.GAPS_RESOLVE))]
EstimateAccepter = Annotated[Principal, Depends(require_permission(Perm.ESTIMATES_ACCEPT))]
RequestSender = Annotated[Principal, Depends(require_permission(Perm.REQUESTS_SEND))]


class IssueNoteBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class IssueValueBody(BaseModel):
    value: Any = Field(description="The value to write into the record; validated against the standard first.")
    note: str | None = Field(default=None, max_length=500)


class IssueActionOut(BaseModel):
    key: str
    status: str
    value: Any = None


async def _upsert_gap_state(
    db: AsyncSession, principal: Principal, key: str, status_val: str, note: str | None
) -> None:
    row = await db.scalar(select(GapState).where(GapState.gap_id == key))
    if row is None:
        row = GapState(
            tenant_id=principal.tenant_id, gap_id=key, status=status_val, note=note, updated_by=principal.user_id
        )
        db.add(row)
    else:
        row.status = status_val
        row.note = note
        row.updated_by = principal.user_id


def _split_key(key: str) -> tuple[str, str]:
    if "|" not in key:
        raise ProblemError(422, "Issue key must have the form `<rid>|<field>`.", title="Invalid issue key")
    rid, field = key.split("|", 1)
    return rid, field


@router.get(
    "/issues",
    summary="Findings and suggested corrections per market (dpData)",
    description="The validation standard (V codes) run on the workspace's stored values, in the shape of the "
    "frontend's `dpSample.js` `dpData`: per market `findings` (rule, record, field, value, message, severity), "
    "`suggestions` (the correction the stored evidence supports) and `gaps` (with estimates). A rule runs "
    "for a market when the market needs its data point and its scope covers the market.",
)
async def get_issues(principal: IssueReader, db: TenantDB) -> dict[str, Any]:
    tenant = await current_tenant(db)
    markets = _markets(tenant)
    states = {s.gap_id: s.status for s in (await db.scalars(select(GapState))).all()}
    return standard.issues(await catalog.all_products(db), markets, states=states)


@router.get(
    "/standard",
    summary="The validation standard",
    description="Every V code with its text and, for the ones the backend runs, its parameters (`run`).",
)
async def get_standard(principal: IssueReader) -> list[dict[str, Any]]:
    return standard.rules()


@router.post(
    "/issues/{key}/accept",
    response_model=IssueActionOut,
    summary="Accept an estimated value for a gap",
    description="Writes the proposed estimate into the record with source `estimate`, marks the gap resolved in "
    "`gap_states`, and records an audit event.",
)
async def accept_issue_estimate(
    key: str,
    principal: EstimateAccepter,
    db: TenantDB,
    body: IssueNoteBody | None = Body(default=None),
) -> IssueActionOut:
    tenant = await current_tenant(db)
    products = await catalog.all_products(db)
    all_issues = standard.issues(products, _markets(tenant))
    gap = next((g for mk in all_issues.values() for g in mk["gaps"] if g["key"] == key), None)
    if gap is None:
        raise ProblemError(404, f"No open gap with key {key}.", title="Gap not found")
    if not gap.get("est"):
        raise ProblemError(422, f"Gap {key} has no estimated value.", title="Gap is not estimable")
    val = gap["est"]["value"]
    _, product, old_val = standard.apply_value(products, gap["rid"], gap["field"], val, source="estimate")
    await _upsert_gap_state(db, principal, key, "resolved", body.note if body else None)
    await record_audit(
        db,
        principal=principal,
        action="issue.estimate_accepted",
        entity_type="product",
        entity_id=product.id,
        before={"rid": gap["rid"], "field": gap["field"], "value": old_val},
        after={"rid": gap["rid"], "field": gap["field"], "value": str(val), "rule": gap["est"]["rule"]},
    )
    return IssueActionOut(key=key, status="resolved", value=val)


@router.post(
    "/issues/{key}/request",
    response_model=IssueActionOut,
    summary="Request primary data for an issue",
    description="Marks the issue `requested` in `gap_states` and records an audit event.",
)
async def request_issue_data(
    key: str,
    principal: RequestSender,
    db: TenantDB,
    body: IssueNoteBody | None = Body(default=None),
) -> IssueActionOut:
    rid, field = _split_key(key)
    products = await catalog.all_products(db)
    found = standard.find_record(products, rid)
    if found is None:
        raise ProblemError(404, f"No record {rid} in this workspace.", title="Record not found")
    on, product, target = found
    supplier = catalog.value(target.fields, "supplier_id") if on == "component" else ""
    target_type = "vendor" if supplier else "department"
    target_name = supplier or "Compliance"
    comp_name = catalog.value(target.fields, "component_name") if on == "component" else ""
    req = await reqs.create_request(
        db,
        principal.tenant_id,
        target_type=target_type,
        target=target_name,
        kind="missing_data",
        items=[{"key": key, "rid": rid, "sku": product.sku, "comp": comp_name, "field": field}],
        sent_by=principal.user_id,
    )
    await _upsert_gap_state(db, principal, key, "requested", body.note if body else None)
    await record_audit(
        db,
        principal=principal,
        action="issue.requested",
        entity_type="product",
        entity_id=product.id,
        after={"key": key, "field": field, "request_id": str(req.id), "note": body.note if body else None},
    )
    return IssueActionOut(key=key, status="requested")


@router.post(
    "/issues/{key}/approve",
    response_model=IssueActionOut,
    summary="Approve a suggested correction",
    description="Writes the evidence-backed correction into the record with source `correction`, marks the issue "
    "resolved in `gap_states`, and records an audit event.",
)
async def approve_issue_correction(
    key: str,
    principal: EstimateAccepter,
    db: TenantDB,
    body: IssueNoteBody | None = Body(default=None),
) -> IssueActionOut:
    tenant = await current_tenant(db)
    products = await catalog.all_products(db)
    all_issues = standard.issues(products, _markets(tenant))
    sug = next((s for mk in all_issues.values() for s in mk["suggestions"] if s["key"] == key), None)
    if sug is None:
        raise ProblemError(404, f"No suggested correction for {key}.", title="Suggestion not found")
    _, product, old_val = standard.apply_value(products, sug["rid"], sug["field"], sug["to"], source="correction")
    await wb_mod.enqueue_writeback(
        db,
        principal.tenant_id,
        principal.user_id,
        rid=sug["rid"],
        sku=sug["sku"],
        field=sug["field"],
        system_value=old_val,
        platform_value=str(sug["to"]),
        why=sug.get("basis", ""),
        system="trace_one" if sug["rid"] != sug["sku"] else "snowflake",
    )
    await _upsert_gap_state(db, principal, key, "resolved", body.note if body else None)
    await record_audit(
        db,
        principal=principal,
        action="issue.correction_approved",
        entity_type="product",
        entity_id=product.id,
        before={"rid": sug["rid"], "field": sug["field"], "value": old_val},
        after={"rid": sug["rid"], "field": sug["field"], "value": sug["to"], "rule": sug["rule"]},
    )
    return IssueActionOut(key=key, status="resolved", value=sug["to"])


@router.post(
    "/issues/{key}/dismiss",
    response_model=IssueActionOut,
    summary="Dismiss an issue",
    description="Marks the issue `dismissed` in `gap_states` so it no longer appears as open, and records an audit "
    "event.",
)
async def dismiss_issue(
    key: str,
    principal: EstimateAccepter,
    db: TenantDB,
    body: IssueNoteBody | None = Body(default=None),
) -> IssueActionOut:
    rid, field = _split_key(key)
    products = await catalog.all_products(db)
    found = standard.find_record(products, rid)
    if found is None:
        raise ProblemError(404, f"No record {rid} in this workspace.", title="Record not found")
    _, product, _ = found
    await _upsert_gap_state(db, principal, key, "dismissed", body.note if body else None)
    await record_audit(
        db,
        principal=principal,
        action="issue.dismissed",
        entity_type="product",
        entity_id=product.id,
        after={"key": key, "field": field, "note": body.note if body else None},
    )
    return IssueActionOut(key=key, status="dismissed")


@router.post(
    "/issues/{key}/value",
    response_model=IssueActionOut,
    summary="Fix an issue with a typed value",
    description="Validates the value against the validation standard first; if valid, writes it into the record "
    "with source `manual`, marks the issue resolved in `gap_states`, and records an audit event.",
)
async def set_issue_value(
    key: str,
    body: IssueValueBody,
    principal: IssueResolver,
    db: TenantDB,
) -> IssueActionOut:
    rid, field = _split_key(key)
    products = await catalog.all_products(db)
    found = standard.find_record(products, rid)
    if found is None:
        raise ProblemError(404, f"No record {rid} in this workspace.", title="Record not found")
    on, product, target = found
    err = standard.validate_field(on, field, str(body.value), target.fields)
    if err is not None:
        raise invalid_field(field, err)
    _, _, old_val = standard.apply_value(products, rid, field, body.value, source="manual")
    await _upsert_gap_state(db, principal, key, "resolved", body.note)
    await record_audit(
        db,
        principal=principal,
        action="issue.value_set",
        entity_type="product",
        entity_id=product.id,
        before={"rid": rid, "field": field, "value": old_val},
        after={"rid": rid, "field": field, "value": str(body.value)},
    )
    return IssueActionOut(key=key, status="resolved", value=body.value)


# ── Data requests (B4: vendor & department requests, answers) ───────────────
class CreateRequestBody(BaseModel):
    target_type: Literal["vendor", "department"] = "vendor"
    target: str = Field(min_length=1, max_length=64, description="Partner code (V-*) or department name.")
    kind: Literal["collection", "missing_data", "confirmation"] = "missing_data"
    items: list[dict[str, Any]] = Field(default_factory=list, description="Issues/fields requested.")
    due_date: date | None = None


@router.get(
    "/requests",
    summary="List data requests for the workspace",
    description="Every vendor or department data request with its items, status and answers.",
)
async def list_data_requests(principal: IssueReader, db: TenantDB) -> list[dict[str, Any]]:
    return [reqs.serialize(r) for r in await reqs.list_requests(db)]


@router.post(
    "/requests",
    status_code=201,
    summary="Create a data request",
    description="Creates a vendor or department data request (`requests.send`), audited.",
)
async def create_data_request(body: CreateRequestBody, principal: RequestSender, db: TenantDB) -> dict[str, Any]:
    row = await reqs.create_request(
        db,
        principal.tenant_id,
        target_type=body.target_type,
        target=body.target,
        kind=body.kind,
        items=body.items,
        due_date=body.due_date,
        sent_by=principal.user_id,
    )
    await record_audit(
        db,
        principal=principal,
        action="request.sent",
        entity_type="data_request",
        entity_id=row.id,
        after={"target_type": body.target_type, "target": body.target, "kind": body.kind, "items": len(body.items)},
    )
    return reqs.serialize(row)


@router.post(
    "/requests/{request_id}/withdraw",
    summary="Withdraw a data request",
    description="Marks the request `withdrawn` (`requests.send`), audited.",
)
async def withdraw_data_request(request_id: uuid.UUID, principal: RequestSender, db: TenantDB) -> dict[str, Any]:
    row = await db.scalar(select(reqs.DataRequest).where(reqs.DataRequest.id == request_id))
    if row is None:
        raise ProblemError(404, f"No request {request_id} in this workspace.", title="Request not found")
    before_status = row.status
    row.status = "withdrawn"
    await db.flush()
    await db.refresh(row, ["answers"])
    await record_audit(
        db,
        principal=principal,
        action="request.withdrawn",
        entity_type="data_request",
        entity_id=row.id,
        before={"status": before_status},
        after={"status": "withdrawn"},
    )
    return reqs.serialize(row)


# ── Notifications (B4: reminders, overdue alerts) ───────────────────────────
@router.get(
    "/notifications",
    summary="List notifications for the current user",
    description="Reminders, overdue request alerts and updates for the signed-in user in this workspace.",
)
async def list_user_notifications(principal: Reader, db: TenantDB) -> list[dict[str, Any]]:
    return [notifs.serialize(n) for n in await notifs.list_notifications(db, principal.user_id)]


@router.post(
    "/notifications/{notification_id}/read",
    summary="Mark a notification as read",
    description="Sets `read_at` on the notification if it belongs to this workspace.",
)
async def mark_notification_read(notification_id: uuid.UUID, principal: Reader, db: TenantDB) -> dict[str, Any]:
    row = await db.scalar(select(notifs.Notification).where(notifs.Notification.id == notification_id))
    if row is None:
        raise ProblemError(404, f"No notification {notification_id}.", title="Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(UTC)
        await db.flush()
    return notifs.serialize(row)


# ── Workspace setup (B6 T20: real tables) ───────────────────────────────────
SettingsManager = Annotated[Principal, Depends(require_permission(Perm.SETTINGS_MANAGE))]


@router.get(
    "/setup",
    summary="Get workspace setup from real tables",
    description="Company profile, markets, legal entities and team metadata from `tenants`, `legal_entities` "
    "and `memberships`.",
)
async def get_workspace_setup(principal: Reader, db: TenantDB) -> dict[str, Any]:
    tenant = await current_tenant(db)
    if tenant is None:
        raise ProblemError(404, "Workspace not found")
    members = await client_setup.load_members(db, tenant.id)
    return client_setup.serialize_setup(tenant, members)


@router.put(
    "/setup",
    summary="Update workspace setup",
    description="Updates company profile, markets, legal entities and team metadata (`settings.manage`). "
    "Granting or removing admin roles requires `admins.manage`.",
)
async def put_workspace_setup(
    principal: SettingsManager, db: TenantDB, body: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    tenant = await current_tenant(db)
    if tenant is None:
        raise ProblemError(404, "Workspace not found")
    return await client_setup.update_setup(db, principal, tenant, body)


# ── Obligations and calendar (B6 T21) ───────────────────────────────────────
ComplianceReader = Annotated[Principal, Depends(require_permission(Perm.COMPLIANCE_READ))]


class ReminderBody(BaseModel):
    date: date
    title: str = Field(min_length=1, max_length=255)
    note: str = Field(default="", max_length=1000)


@router.get(
    "/obligations",
    summary="List workspace obligations and personal reminders",
    description="Returns scheduled compliance obligations (with last year's filing) and personal calendar reminders.",
)
async def get_obligations(principal: ComplianceReader, db: TenantDB) -> dict[str, Any]:
    return await ob_mod.list_obligations(db)


@router.get(
    "/calendar.ics",
    summary="Download obligations and reminders as an iCalendar (.ics) file",
    response_class=Response,
)
async def get_calendar_ics(principal: ComplianceReader, db: TenantDB) -> Response:
    tenant = await current_tenant(db)
    data = await ob_mod.list_obligations(db)
    ics = ob_mod.build_ics(
        data["obligations"], data["reminders"], cal_name=f"{tenant.name if tenant else 'Compliance Hub'} · Deadlines"
    )
    return Response(
        content=ics,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="compliance-obligations.ics"'},
    )


@router.post(
    "/reminders",
    status_code=201,
    summary="Add a personal calendar reminder",
)
async def create_reminder(body: ReminderBody, principal: Reader, db: TenantDB) -> dict[str, Any]:
    row = ob_mod.CalendarReminder(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        date=body.date,
        title=body.title.strip(),
        note=body.note.strip(),
    )
    db.add(row)
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="reminder.created",
        entity_type="calendar_reminder",
        entity_id=row.id,
        after={"date": body.date.isoformat(), "title": row.title},
    )
    return ob_mod.serialize_reminder(row)


@router.delete(
    "/reminders/{reminder_id}",
    status_code=204,
    summary="Delete a personal calendar reminder",
)
async def delete_reminder(reminder_id: uuid.UUID, principal: Reader, db: TenantDB) -> None:
    row = await db.scalar(select(ob_mod.CalendarReminder).where(ob_mod.CalendarReminder.id == reminder_id))
    if row is None:
        raise ProblemError(404, "Reminder not found")
    await db.delete(row)
    await record_audit(
        db,
        principal=principal,
        action="reminder.deleted",
        entity_type="calendar_reminder",
        entity_id=reminder_id,
        before={"date": row.date.isoformat(), "title": row.title},
    )


# ── Files and evidence library (B7 T25) ─────────────────────────────────────
ProductManager = Annotated[Principal, Depends(require_permission(Perm.PRODUCTS_MANAGE))]


class FileUploadBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=120)
    content_base64: str = Field(min_length=1)
    category: Literal["evidence", "doc", "report", "technical_file"] = "evidence"
    linked_type: str | None = Field(default=None, max_length=32)
    linked_id: str | None = Field(default=None, max_length=120)


@router.post(
    "/files",
    status_code=201,
    summary="Upload a file to S3/MinIO storage",
    description="Validates size (≤ 10 MB) and content type, stores bytes in S3/MinIO, saves metadata in `files`, "
    "and records an audit event.",
)
async def upload_client_file(body: FileUploadBody, principal: ProductManager, db: TenantDB) -> dict[str, Any]:
    raw = validate_upload(body.name, body.content_type, body.content_base64)
    row = await save_file(
        db,
        principal.tenant_id,
        principal.user_id,
        name=body.name,
        content_type=body.content_type,
        data=raw,
        category=body.category,
        linked_type=body.linked_type,
        linked_id=body.linked_id,
    )
    await record_audit(
        db,
        principal=principal,
        action="file.uploaded",
        entity_type="file",
        entity_id=row.id,
        after={"name": row.name, "size": row.size, "category": row.category, "linked_id": row.linked_id},
    )
    return serialize_file(row, include_url=True)


@router.get(
    "/files/{file_id}",
    summary="Get file metadata and a signed download URL",
)
async def get_client_file(file_id: uuid.UUID, principal: Reader, db: TenantDB) -> dict[str, Any]:
    row = await db.scalar(select(StoredFile).where(StoredFile.id == file_id))
    if row is None:
        raise ProblemError(404, "File not found")
    return serialize_file(row, include_url=True)


@router.get(
    "/evidence",
    summary="List evidence and stored files in the workspace",
)
async def list_client_evidence(
    principal: Reader,
    db: TenantDB,
    category: str | None = None,
    linked_type: str | None = None,
    linked_id: str | None = None,
) -> list[dict[str, Any]]:
    rows = await list_evidence(db, category=category, linked_type=linked_type, linked_id=linked_id)
    return [serialize_file(r) for r in rows]


# ── Dataset lock and versions (B6 T22) ──────────────────────────────────────
DatasetApprover = Annotated[Principal, Depends(require_permission(Perm.DATASET_APPROVE))]


class DatasetLockBody(BaseModel):
    period: str = Field(default="", max_length=32)
    note: str = Field(default="", max_length=500)


@router.get(
    "/dataset",
    summary="Get the latest dataset lock status and version",
)
async def get_dataset_status(principal: Reader, db: TenantDB) -> dict[str, Any]:
    return ds_mod.serialize_dataset(await ds_mod.latest_dataset(db))


@router.post(
    "/dataset/lock",
    status_code=201,
    summary="Lock the current dataset into a frozen version",
    description="Freezes the workspace's catalogue and fees into a numbered `dataset_versions` snapshot "
    "(`dataset.approve`).",
)
async def lock_client_dataset(
    principal: DatasetApprover,
    db: TenantDB,
    body: DatasetLockBody | None = Body(default=None),
) -> dict[str, Any]:
    tenant = await current_tenant(db)
    markets = _markets(tenant)
    products = await catalog.all_products(db)
    partners = list((await db.scalars(select(Partner).order_by(Partner.code))).all())
    reg = await _registry(db)
    snapshot = ds_mod.build_snapshot(products, partners, markets, reg)
    row = await ds_mod.lock_dataset(
        db,
        principal.tenant_id,
        principal.user_id,
        principal.email,
        period=body.period if body else "",
        note=body.note if body else "",
        snapshot=snapshot,
    )
    await record_audit(
        db,
        principal=principal,
        action="dataset.locked",
        entity_type="dataset_version",
        entity_id=row.id,
        after={"version": row.version, "period": row.period, "skus": len(snapshot["catalogue"]["skus"])},
    )
    return ds_mod.serialize_dataset(row)


@router.post(
    "/dataset/unlock",
    summary="Unlock the active dataset version",
)
async def unlock_client_dataset(principal: DatasetApprover, db: TenantDB) -> dict[str, Any]:
    row = await ds_mod.unlock_dataset(db, principal.user_id)
    await record_audit(
        db,
        principal=principal,
        action="dataset.unlocked",
        entity_type="dataset_version",
        entity_id=row.id,
        after={"version": row.version, "locked": False},
    )
    return ds_mod.serialize_dataset(row)


# ── Reports: UK RPD & exports (B6 T23) ──────────────────────────────────────
ReportDownloader = Annotated[Principal, Depends(require_permission(Perm.REPORTS_DOWNLOAD))]


@router.get(
    "/reports",
    summary="List exported reports",
)
async def list_client_reports(principal: ReportDownloader, db: TenantDB) -> list[dict[str, Any]]:
    return [serialize_file(r, include_url=True) for r in await list_evidence(db, category="report")]


@router.get(
    "/reports/uk-rpd",
    summary="Generate and download the UK EPR RPD CSV from the locked dataset",
    description="Builds the Defra RPD CSV from the active locked dataset version (`reports.download`). "
    "Refuses with 422 and the Defra error list if any check fails; otherwise stores the export in `files`.",
    response_class=Response,
)
async def download_uk_rpd(
    principal: ReportDownloader,
    db: TenantDB,
    period: str = "2026-H2",
    share: float = 0.5,
) -> Response:
    locked = await ds_mod.active_locked_dataset(db)
    if locked is None:
        raise ProblemError(409, "Lock the dataset before exporting the UK RPD file.", title="Dataset not locked")
    tenant = await current_tenant(db)
    uk_ent = next((e for e in (tenant.legal_entities if tenant else []) if e.country == "UK"), None)
    org_id = uk_ent.registration_number if uk_ent else ""
    size_code = uk_rpd.SIZE_CODE.get(uk_ent.company_size if uk_ent else "Large", "L")
    snap = locked.snapshot
    comp_by_id = {c["id"]: c for s in snap.get("catalogue", {}).get("skus", []) for c in s.get("components", [])}
    lines = (snap.get("fees") or {}).get("lines", [])
    inputs = uk_rpd.rpd_inputs_from_lines(
        lines, org_id=org_id, size=size_code, period=period, share=share, comp_by_id=comp_by_id
    )
    rpd_out = uk_rpd.rpd_file(inputs)
    if not rpd_out["ok"]:
        raise ProblemError(
            422,
            f"{len(rpd_out['errors'])} Defra check(s) failed: {rpd_out['errors'][0]['column']}: "
            f"{rpd_out['errors'][0]['message']}",
            title="RPD validation failed",
        )
    csv_text = uk_rpd.to_csv(rpd_out)
    stored = await save_file(
        db,
        principal.tenant_id,
        principal.user_id,
        name=f"uk-rpd-{period}-v{locked.version}.csv",
        content_type="text/csv",
        data=csv_text.encode("utf-8"),
        category="report",
        linked_type="uk_rpd",
        linked_id=period,
    )
    await record_audit(
        db,
        principal=principal,
        action="report.uk_rpd_exported",
        entity_type="file",
        entity_id=stored.id,
        after={"period": period, "dataset_version": locked.version, "rows": len(rpd_out["rows"])},
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stored.name}"',
            "X-File-Id": str(stored.id),
        },
    )


@router.get(
    "/reports/dk-report",
    summary="Generate and download the Denmark EPR report CSV from the locked dataset",
    description="Builds the Denmark PRO/DPA CSV from the active locked dataset version (`reports.download`), "
    "stores it in `files`, and audits the export.",
    response_class=Response,
)
async def download_dk_report(principal: ReportDownloader, db: TenantDB, period: str = "2026-Q3") -> Response:
    locked = await ds_mod.active_locked_dataset(db)
    if locked is None:
        raise ProblemError(409, "Lock the dataset before exporting the Denmark report.", title="Dataset not locked")
    csv_text, row_count = dk_report.to_csv(locked.snapshot)
    stored = await save_file(
        db,
        principal.tenant_id,
        principal.user_id,
        name=f"dk-report-{period}-v{locked.version}.csv",
        content_type="text/csv",
        data=csv_text.encode("utf-8"),
        category="report",
        linked_type="dk_report",
        linked_id=period,
    )
    await record_audit(
        db,
        principal=principal,
        action="report.dk_exported",
        entity_type="file",
        entity_id=stored.id,
        after={"period": period, "dataset_version": locked.version, "rows": row_count},
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stored.name}"',
            "X-File-Id": str(stored.id),
        },
    )


# ── Filings (B6 T24) ────────────────────────────────────────────────────────
FilingSubmitter = Annotated[Principal, Depends(require_permission(Perm.FILINGS_SUBMIT))]


class FilingSubmitBody(BaseModel):
    receipt: str = Field(default="", max_length=120)
    invoice: str = Field(default="", max_length=120)
    file_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=1000)


@router.get("/filings", summary="List compliance filings for the workspace")
async def list_client_filings(principal: ComplianceReader, db: TenantDB) -> list[dict[str, Any]]:
    return [filings_mod.serialize_filing(f) for f in await filings_mod.list_filings(db)]


@router.post(
    "/filings/{filing_id}/submit",
    summary="Submit a compliance filing",
    description="Marks the filing submitted with receipt/invoice and file reference (`filings.submit`), audited.",
)
async def submit_client_filing(
    filing_id: uuid.UUID,
    principal: FilingSubmitter,
    db: TenantDB,
    body: FilingSubmitBody | None = Body(default=None),
) -> dict[str, Any]:
    row = await db.scalar(select(filings_mod.Filing).where(filings_mod.Filing.id == filing_id))
    if row is None:
        raise ProblemError(404, "Filing not found")
    before = filings_mod.serialize_filing(row)
    await filings_mod.submit_filing(
        db,
        row,
        principal.user_id,
        principal.email,
        receipt=body.receipt if body else "",
        invoice=body.invoice if body else "",
        file_id=body.file_id if body else None,
        note=body.note if body else "",
    )
    after = filings_mod.serialize_filing(row)
    await record_audit(
        db,
        principal=principal,
        action="filing.submitted",
        entity_type="filing",
        entity_id=row.id,
        before=before,
        after=after,
    )
    return after


# ── Declarations of Conformity (B7 T26) ─────────────────────────────────────
DocSigner = Annotated[Principal, Depends(require_permission(Perm.DOCS_SIGN))]
DocDownloader = Annotated[Principal, Depends(require_permission(Perm.DOCS_DOWNLOAD))]


class DocSignBody(BaseModel):
    signatory: str | None = Field(default=None, max_length=255)
    lang: Literal["en", "da"] = "en"


@router.get("/docs", summary="List Declarations of Conformity status per SKU")
async def list_client_docs(principal: ComplianceReader, db: TenantDB) -> list[dict[str, Any]]:
    return await docs_mod.list_docs(db, await catalog.all_products(db))


@router.post(
    "/docs/{sku}/sign",
    summary="Sign and issue a Declaration of Conformity for a SKU",
    description="Checks readiness, freezes the DoC into `files` and marks it `issued` in `docs` "
    "(`docs.sign`), audited.",
)
async def sign_client_doc(
    sku: str,
    principal: DocSigner,
    db: TenantDB,
    body: DocSignBody | None = Body(default=None),
) -> dict[str, Any]:
    product = await catalog.get_by_sku(db, sku)
    if product is None:
        raise ProblemError(404, "Product not found")
    tenant = await current_tenant(db)
    fallback = tenant.name if tenant else ""
    if tenant:
        dk = next((e for e in tenant.legal_entities if e.country == "DK"), None)
        if dk:
            fallback = dk.name
    signatory = (
        (body.signatory if body and body.signatory else "")
        or (tenant.doc_signatory if tenant else "")
        or principal.email
    )
    rec = await docs_mod.sign_doc(
        db,
        principal.tenant_id,
        principal.user_id,
        product,
        signatory=signatory,
        manufacturer_fallback=fallback,
        lang=body.lang if body else "en",
    )
    await record_audit(
        db,
        principal=principal,
        action="doc.signed",
        entity_type="doc",
        entity_id=rec.id,
        after={"sku": sku, "version": rec.version, "signatory": signatory, "file_id": str(rec.file_id)},
    )
    return docs_mod.serialize_doc(product, rec)


@router.get("/docs/{doc_id}/file", summary="Get the frozen issued DoC file and signed URL")
async def get_client_doc_file(doc_id: uuid.UUID, principal: DocDownloader, db: TenantDB) -> dict[str, Any]:
    rec = await db.scalar(select(docs_mod.DocRecord).where(docs_mod.DocRecord.id == doc_id))
    if rec is None or rec.file_id is None:
        raise ProblemError(404, "Issued DoC file not found")
    f = await db.scalar(select(StoredFile).where(StoredFile.id == rec.file_id))
    if f is None:
        raise ProblemError(404, "Stored file not found")
    return serialize_file(f, include_url=True)


class DocShareBody(BaseModel):
    sent_to: str = Field(min_length=1, max_length=320)
    lang: Literal["en", "da"] = "en"
    note: str = Field(default="", max_length=500)


@router.get("/docs/shares", summary="List DoC sharing history")
async def list_client_doc_shares(principal: ComplianceReader, db: TenantDB) -> list[dict[str, Any]]:
    return [docs_mod.serialize_share(s) for s in await docs_mod.list_shares(db)]


@router.post(
    "/docs/{doc_id}/share",
    status_code=201,
    summary="Record sharing an issued DoC (no email sent yet)",
    description="Records the share in `doc_shares` (`docs.sign`), audited. Email sending waits for an email service.",
)
async def share_client_doc(
    doc_id: uuid.UUID,
    body: DocShareBody,
    principal: DocSigner,
    db: TenantDB,
) -> dict[str, Any]:
    doc = await db.scalar(select(docs_mod.DocRecord).where(docs_mod.DocRecord.id == doc_id))
    if doc is None:
        raise ProblemError(404, "DoC not found")
    row = await docs_mod.share_doc(
        db, principal.tenant_id, principal.user_id, doc, sent_to=body.sent_to, lang=body.lang, note=body.note
    )
    await record_audit(
        db,
        principal=principal,
        action="doc.shared",
        entity_type="doc_share",
        entity_id=row.id,
        after={"doc_id": str(doc_id), "sent_to": row.sent_to, "lang": row.lang},
    )
    return docs_mod.serialize_share(row)


# ── Write-back queue and export files (B8 T28) ──────────────────────────────
WritebackActor = Annotated[Principal, Depends(require_permission(Perm.DATA_WRITEBACK))]


@router.get("/writeback", summary="List write-back queue items")
async def list_writeback_items(principal: IssueReader, db: TenantDB) -> list[dict[str, Any]]:
    return [wb_mod.serialize_writeback(w) for w in await wb_mod.list_writeback(db)]


@router.post(
    "/writeback/{system}/export",
    summary="Export write-back file for SAP or Trace One",
    description="Generates a mass-change CSV for `sap` or `trace_one`, stores it in `files`, marks items `sent`, "
    "and audits (`data.writeback`). Refuses `snowflake` (read-only).",
    response_class=Response,
)
async def export_writeback_file(system: str, principal: WritebackActor, db: TenantDB) -> Response:
    items = await wb_mod.list_writeback(db)
    csv_text = wb_mod.export_csv(items, system)
    sys_key = system.lower().replace("-", "_")
    stored = await save_file(
        db,
        principal.tenant_id,
        principal.user_id,
        name=f"writeback-{sys_key}.csv",
        content_type="text/csv",
        data=csv_text.encode("utf-8"),
        category="report",
        linked_type="writeback",
        linked_id=sys_key,
    )
    await record_audit(
        db,
        principal=principal,
        action="writeback.exported",
        entity_type="file",
        entity_id=stored.id,
        after={"system": sys_key, "items": sum(1 for i in items if i.system == sys_key and i.status == "sent")},
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{stored.name}"', "X-File-Id": str(stored.id)},
    )


# ── Action tracker (B9 T29) ─────────────────────────────────────────────────
InsightsReader = Annotated[Principal, Depends(require_permission(Perm.COMPLIANCE_READ))]
ActionActor = Annotated[Principal, Depends(require_permission(Perm.ACTIONS_MANAGE))]


class ClientActionCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    detail: str = ""
    recommendation_id: str | None = Field(default=None, max_length=160)
    kind: str = Field(default="recommendation", max_length=32)
    regime: str | None = Field(default=None, max_length=16)
    sku: str | None = Field(default=None, max_length=64)
    owner: str = Field(default="", max_length=255)
    assignee_id: str | None = Field(default=None, max_length=32)
    due: date | None = None
    status: str = Field(default="Proposed", max_length=24)
    impact_value: float | None = None
    impact_label: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, max_length=3)


class ClientActionPatch(BaseModel):
    owner: str | None = Field(default=None, max_length=255)
    assignee_id: str | None = Field(default=None, max_length=32)
    due: date | None = None


class ClientActionStepIn(BaseModel):
    status: str = Field(..., max_length=24)


class ClientActionNudgeIn(BaseModel):
    to: str = Field(..., min_length=1, max_length=255)


class ClientActionShelveIn(BaseModel):
    shelved: bool = True


async def _get_action_or_404(db: AsyncSession, action_id: uuid.UUID) -> ActionItem:
    item = await db.get(ActionItem, action_id)
    if item is None:
        raise ProblemError(404, "Action not found.")
    return item


@router.get("/actions", summary="List action tracker items")
async def list_client_actions(_: InsightsReader, db: TenantDB) -> list[dict[str, Any]]:
    rows = await db.scalars(select(ActionItem).order_by(ActionItem.created_at.desc()))
    return [actions_mod.action_out(a) for a in rows]


@router.post("/actions", status_code=201, summary="Create an action tracker item")
async def create_client_action(payload: ClientActionCreate, principal: ActionActor, db: TenantDB) -> dict[str, Any]:
    if payload.recommendation_id:
        existing = await db.scalar(select(ActionItem).where(ActionItem.recommendation_id == payload.recommendation_id))
        if existing is not None:
            return actions_mod.action_out(existing)
    assert principal.tenant_id is not None
    today = datetime.now(UTC).date()
    actor = principal.email
    item = ActionItem(
        tenant_id=principal.tenant_id,
        created_by=principal.user_id,
        title=payload.title,
        detail=payload.detail,
        recommendation_id=payload.recommendation_id,
        kind=payload.kind,
        regime=payload.regime,
        sku=payload.sku,
        owner=payload.owner,
        assignee_id=payload.assignee_id,
        due_date=payload.due,
        status=payload.status,
        assigned_by=actor,
        assigned_on=today,
        updated_on=today,
        history=[{"st": payload.status, "who": actor, "on": today.isoformat()}],
        nudges=[],
        impact_value=payload.impact_value,
        impact_label=payload.impact_label,
        currency=payload.currency,
    )
    db.add(item)
    await db.flush()
    await db.refresh(item)
    await record_audit(
        db,
        principal=principal,
        action="action.created",
        entity_type="action_item",
        entity_id=item.id,
        after={"title": item.title, "recommendation_id": item.recommendation_id, "status": item.status},
    )
    return actions_mod.action_out(item)


@router.patch("/actions/{action_id}", summary="Update action assignee, owner or due date")
async def patch_client_action(
    action_id: uuid.UUID, payload: ClientActionPatch, principal: ActionActor, db: TenantDB
) -> dict[str, Any]:
    item = await _get_action_or_404(db, action_id)
    before = {
        "owner": item.owner,
        "assignee_id": item.assignee_id,
        "due": item.due_date.isoformat() if item.due_date else None,
    }
    data = payload.model_dump(exclude_unset=True)
    if "owner" in data and data["owner"] is not None:
        item.owner = data["owner"]
    if "assignee_id" in data:
        item.assignee_id = data["assignee_id"]
    if "due" in data:
        item.due_date = data["due"]
    item.updated_on = datetime.now(UTC).date()
    await db.flush()
    await db.refresh(item)
    await record_audit(
        db,
        principal=principal,
        action="action.updated",
        entity_type="action_item",
        entity_id=item.id,
        before=before,
        after={
            "owner": item.owner,
            "assignee_id": item.assignee_id,
            "due": item.due_date.isoformat() if item.due_date else None,
        },
    )
    return actions_mod.action_out(item)


@router.post("/actions/{action_id}/step", summary="Move an action to a new tracker step")
async def step_client_action(
    action_id: uuid.UUID, payload: ClientActionStepIn, principal: ActionActor, db: TenantDB
) -> dict[str, Any]:
    item = await _get_action_or_404(db, action_id)
    diff = actions_mod.move_step(item, status=payload.status, actor=principal.email)
    await db.flush()
    await db.refresh(item)
    await record_audit(
        db,
        principal=principal,
        action="action.step_moved",
        entity_type="action_item",
        entity_id=item.id,
        before=diff["before"],
        after=diff["after"],
    )
    return actions_mod.action_out(item)


@router.post("/actions/{action_id}/nudge", summary="Send a nudge on an action item")
async def nudge_client_action(
    action_id: uuid.UUID, payload: ClientActionNudgeIn, principal: ActionActor, db: TenantDB
) -> dict[str, Any]:
    item = await _get_action_or_404(db, action_id)
    entry = actions_mod.add_nudge(item, by=principal.email, to=payload.to)
    await db.flush()
    await db.refresh(item)
    await record_audit(
        db,
        principal=principal,
        action="action.nudged",
        entity_type="action_item",
        entity_id=item.id,
        after=entry,
    )
    return actions_mod.action_out(item)


@router.post("/actions/{action_id}/shelve", summary="Shelve or unshelve an action item")
async def shelve_client_action(
    action_id: uuid.UUID, payload: ClientActionShelveIn, principal: ActionActor, db: TenantDB
) -> dict[str, Any]:
    item = await _get_action_or_404(db, action_id)
    diff = actions_mod.set_shelved(item, shelved=payload.shelved, actor=principal.email)
    await db.flush()
    await db.refresh(item)
    await record_audit(
        db,
        principal=principal,
        action="action.shelved" if payload.shelved else "action.unshelved",
        entity_type="action_item",
        entity_id=item.id,
        before=diff["before"],
        after=diff["after"],
    )
    return actions_mod.action_out(item)


# ── Saved scenarios and hotspots (B9 T30) ───────────────────────────────────
ScenarioActor = Annotated[Principal, Depends(require_permission(Perm.SCENARIOS_MODEL))]


class ClientScenarioIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    owner: str = Field(default="", max_length=255)
    changes: dict[str, Any] = Field(default_factory=dict)
    growth: dict[str, Any] = Field(default_factory=dict)
    uplift: dict[str, Any] = Field(default_factory=dict)
    pack_cost: dict[str, Any] = Field(default_factory=dict)


def _scenario_out(s: Scenario) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "name": s.name,
        "owner": s.owner,
        "changes": dict(s.changes or {}),
        "growth": dict(s.growth or {}),
        "uplift": dict(s.uplift or {}),
        "pack_cost": dict(s.pack_cost or {}),
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


@router.get("/scenarios", summary="List saved scenarios")
async def list_client_scenarios(_: InsightsReader, db: TenantDB) -> list[dict[str, Any]]:
    rows = await db.scalars(select(Scenario).order_by(Scenario.created_at.desc()))
    return [_scenario_out(s) for s in rows]


@router.post("/scenarios", status_code=201, summary="Save a scenario")
async def create_client_scenario(payload: ClientScenarioIn, principal: ScenarioActor, db: TenantDB) -> dict[str, Any]:
    assert principal.tenant_id is not None
    row = Scenario(
        tenant_id=principal.tenant_id,
        created_by=principal.user_id,
        name=payload.name,
        owner=payload.owner or principal.email,
        changes=payload.changes,
        growth=payload.growth,
        uplift=payload.uplift,
        pack_cost=payload.pack_cost,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    await record_audit(
        db,
        principal=principal,
        action="scenario.created",
        entity_type="scenario",
        entity_id=row.id,
        after={"name": row.name},
    )
    return _scenario_out(row)


@router.delete("/scenarios/{scenario_id}", status_code=204, summary="Delete a saved scenario")
async def delete_client_scenario(scenario_id: uuid.UUID, principal: ScenarioActor, db: TenantDB) -> None:
    row = await db.get(Scenario, scenario_id)
    if row is None:
        raise ProblemError(404, "Scenario not found.")
    before = {"name": row.name}
    await db.delete(row)
    await record_audit(
        db,
        principal=principal,
        action="scenario.deleted",
        entity_type="scenario",
        entity_id=scenario_id,
        before=before,
    )


@router.get("/hotspots", summary="Hotspots and fee-drill records computed from /client/fees")
async def get_client_hotspots(_: FeeReader, db: TenantDB, on: date | None = None) -> dict[str, Any]:
    skus, markets = await _rated(db)
    reg = await _registry(db)
    fees_out = fees.calculate(skus, reg, markets, on=on)
    return hotspots_mod.compute_hotspots(fees_out, skus, reg.fx)


# ── Change log (B9 T31) ─────────────────────────────────────────────────────
@router.get("/change-log", summary="Workspace change log from audit_events")
async def get_client_change_log(
    _: Reader,
    db: TenantDB,
    kind: str | None = None,
    q: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    capped = max(1, min(limit, 1000))
    rows = (await db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(capped))).all()
    entries = [change_log.serialize_event(r) for r in rows]
    return change_log.filter_entries(entries, kind=kind, q=q)


@router.get("/change-log/export", summary="Export workspace change log as CSV", response_class=Response)
async def export_client_change_log(
    _: Annotated[Principal, Depends(require_permission(Perm.REPORTS_DOWNLOAD))],
    db: TenantDB,
    kind: str | None = None,
    q: str | None = None,
) -> Response:
    rows = (await db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(1000))).all()
    entries = change_log.filter_entries([change_log.serialize_event(r) for r in rows], kind=kind, q=q)
    return Response(
        content=change_log.to_csv(entries),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="change-log.csv"'},
    )


# ── Horizon scanning & compliance risk from data (B9 T32) ───────────────────
def _flat_issues(issues_by_market: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for mk_data in issues_by_market.values():
        out.extend(mk_data.get("gaps") or [])
        out.extend(mk_data.get("flags") or [])
    return out


@router.get("/horizon", summary="Horizon requirements with lead-time steps and readiness from open issues")
async def get_client_horizon(_: InsightsReader, db: TenantDB, on: date | None = None) -> dict[str, Any]:
    tenant = await current_tenant(db)
    markets = _markets(tenant)
    states = {s.gap_id: s.status for s in (await db.scalars(select(GapState))).all()}
    issues_by_market = standard.issues(await catalog.all_products(db), markets, states=states)
    reqs = (await db.scalars(select(HorizonRequirement).order_by(HorizonRequirement.code))).all()
    leads = (await db.scalars(select(HorizonLeadClass).order_by(HorizonLeadClass.sort_order))).all()
    lead_months = tenant.horizon_lead_months if hasattr(tenant, "horizon_lead_months") else 3
    return horizon_risk.compute_horizon(
        list(reqs), list(leads), _flat_issues(issues_by_market), lead_months=lead_months, on=on
    )


@router.get("/risk", summary="Compliance risk computed from obligations, filings, open issues, and risks")
async def get_client_risk(_: InsightsReader, db: TenantDB, on: date | None = None) -> dict[str, Any]:
    tenant = await current_tenant(db)
    markets = _markets(tenant)
    states = {s.gap_id: s.status for s in (await db.scalars(select(GapState))).all()}
    issues_by_market = standard.issues(await catalog.all_products(db), markets, states=states)
    obs = (await ob_mod.list_obligations(db))["obligations"]
    filings = [filings_mod.serialize_filing(f) for f in await filings_mod.list_filings(db)]
    risks = (await db.scalars(select(ComplianceRisk).order_by(ComplianceRisk.code))).all()
    return horizon_risk.compute_risk(obs, filings, _flat_issues(issues_by_market), list(risks), on=on)


# ── One call per screen ─────────────────────────────────────────────────────
async def screen_data(screen_id: str, principal: Principal, db: AsyncSession) -> dict[str, Any]:
    need = screens()[screen_id]
    keys = list(need["records"]) + [service.state_key(s) for s in need["state"]]
    rows = await service.load(db, keys)
    ref = await _for_workspace(db, reference())
    return {
        "screen": screen_id,
        "title": SCREEN_TITLES[screen_id],
        "path": need["path"],
        "public": need["public"],
        "catalogue": await _catalogue(db) if need["catalogue"] and principal.has(Perm.PRODUCTS_READ) else None,
        "reference": {k: ref[k] for k in need["reference"]},
        "records": {k: _out(rows.get(k)) for k in need["records"]},
        "state": {store_name(s): _out(rows.get(service.state_key(s))) for s in need["state"]},
    }


def _screen_route(screen_id: str) -> None:
    need = screens()[screen_id]
    parts = (["catalogue"] if need["catalogue"] else []) + [
        f"reference: {', '.join(need['reference']) or 'none'}",
        f"records: {', '.join(need['records']) or 'none'}",
        f"stores: {', '.join(need['state']) or 'none'}",
    ]
    note = (
        "\n\nOpened from a link without signing in in the frontend; until token links are served, "
        "this needs a signed-in user of the workspace."
        if need["public"]
        else ""
    )

    async def endpoint(principal: Reader, db: TenantDB) -> dict[str, Any]:
        return await screen_data(screen_id, principal, db)

    router.add_api_route(
        f"/screens/{screen_id}",
        endpoint,
        methods=["GET"],
        response_model=ScreenData,
        summary=f"Screen: {SCREEN_TITLES[screen_id]} ({need['path']})",
        description=f"Everything `{need['file']}` reads, in one call.\n\n" + "\n".join(f"- {p}" for p in parts) + note,
        name=f"client_screen_{screen_id.replace('-', '_')}",
        operation_id=f"client_screen_{screen_id.replace('-', '_')}",
    )


for _sid in screens():
    _screen_route(_sid)
