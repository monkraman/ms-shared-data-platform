"""Platform admin CRUD and dry-run test for validation standard rules (P0-3)."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.catalog import service as catalog
from app.core.audit import record_audit
from app.core.auth import PlatformDB, Principal, require_permission
from app.core.errors import ProblemError, invalid_field
from app.core.permissions import Perm
from app.core.tenancy import tenant_session
from app.platform.models import Tenant
from app.quality import standard
from app.quality.models import ValidationRule

router = APIRouter(tags=["Validation rules"])

RuleManager = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_RULES_MANAGE))]
RecordKind = Literal["product", "component", "sales"]
_CODE_RE = re.compile(r"^V\d{1,4}$")


class ValidationRuleOut(BaseModel):
    code: str
    dp: str
    name: str
    description: str
    kind: str
    on: str
    field: str
    params: dict[str, Any]
    scope: str
    severity: str
    fail: str | None
    tags: list[str]
    active: bool


class ValidationRuleCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=16)
    dp: str = Field(default="", max_length=16)
    name: str = Field(..., min_length=1, max_length=255)
    description: str = ""
    kind: str = Field(..., min_length=1, max_length=32)
    on: RecordKind = "component"
    field: str = Field(..., min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    scope: str = Field(default="All 7 markets", max_length=64)
    severity: str = Field(default="error", max_length=16)
    fail: str | None = Field(default=None, max_length=16)
    tags: list[str] = Field(default_factory=list)


class ValidationRulePatch(BaseModel):
    dp: str | None = Field(default=None, max_length=16)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    kind: str | None = Field(default=None, min_length=1, max_length=32)
    on: RecordKind | None = None
    field: str | None = Field(default=None, min_length=1, max_length=64)
    params: dict[str, Any] | None = None
    scope: str | None = Field(default=None, max_length=64)
    severity: str | None = Field(default=None, max_length=16)
    fail: str | None = Field(default=None, max_length=16)
    tags: list[str] | None = None
    active: bool | None = None


class RuleDryRunIn(BaseModel):
    tenant_id: uuid.UUID


class RuleDryRunOut(BaseModel):
    code: str
    tenant_id: uuid.UUID
    findings_count: int
    findings: list[dict[str, Any]]


def _out(r: ValidationRule) -> ValidationRuleOut:
    return ValidationRuleOut(
        code=r.code,
        dp=r.dp,
        name=r.name,
        description=r.description,
        kind=r.kind,
        on=r.on,
        field=r.field,
        params=dict(r.params or {}),
        scope=r.scope,
        severity=r.severity,
        fail=r.fail,
        tags=list(r.tags or []),
        active=r.active,
    )


@router.get("/admin/validation-rules", response_model=list[ValidationRuleOut], summary="Validation rules library")
async def list_validation_rules(
    _: RuleManager,
    db: PlatformDB,
    dp: str | None = None,
    kind: str | None = None,
    active: bool | None = None,
) -> list[ValidationRuleOut]:
    stmt = select(ValidationRule).order_by(ValidationRule.code)
    if dp is not None:
        stmt = stmt.where(ValidationRule.dp == dp)
    if kind is not None:
        stmt = stmt.where(ValidationRule.kind == kind)
    if active is not None:
        stmt = stmt.where(ValidationRule.active.is_(active))
    rows = (await db.scalars(stmt)).all()
    return [_out(r) for r in rows]


@router.post(
    "/admin/validation-rules",
    response_model=ValidationRuleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a validation rule",
    responses={409: {"description": "Rule code already exists"}, 422: {"description": "Invalid rule kind or fields"}},
)
async def create_validation_rule(
    payload: ValidationRuleCreate, principal: RuleManager, db: PlatformDB
) -> ValidationRuleOut:
    if not _CODE_RE.fullmatch(payload.code):
        raise invalid_field("code", "Code must match V01..V9999.")
    if payload.kind not in standard.CHECKS:
        raise invalid_field("kind", f"Kind must be one of: {', '.join(sorted(standard.CHECKS))}.")
    if await db.get(ValidationRule, payload.code) is not None:
        raise ProblemError(409, f"Validation rule {payload.code} already exists.")
    rule = ValidationRule(
        code=payload.code,
        dp=payload.dp,
        name=payload.name.strip(),
        description=payload.description.strip(),
        kind=payload.kind,
        on=payload.on,
        field=payload.field.strip(),
        params=dict(payload.params),
        scope=payload.scope,
        severity=payload.severity,
        fail=payload.fail,
        tags=list(payload.tags),
        active=True,
    )
    db.add(rule)
    await db.flush()
    out = _out(rule)
    await record_audit(
        db,
        principal=principal,
        action="validation_rule.created",
        entity_type="validation_rule",
        entity_id=rule.code,
        after=out.model_dump(),
    )
    await standard.refresh_rules(db)
    return out


@router.patch(
    "/admin/validation-rules/{code}",
    response_model=ValidationRuleOut,
    summary="Update or retire a validation rule",
    responses={404: {"description": "Validation rule not found"}, 422: {"description": "Invalid rule kind"}},
)
async def update_validation_rule(
    code: str, payload: ValidationRulePatch, principal: RuleManager, db: PlatformDB
) -> ValidationRuleOut:
    rule = await db.get(ValidationRule, code)
    if rule is None:
        raise ProblemError(404, "Validation rule not found.")
    data = payload.model_dump(exclude_unset=True)
    if "kind" in data and data["kind"] is not None and data["kind"] not in standard.CHECKS:
        raise invalid_field("kind", f"Kind must be one of: {', '.join(sorted(standard.CHECKS))}.")
    before = _out(rule).model_dump()
    for attr, value in data.items():
        if attr in ("name", "description", "field") and value is not None:
            setattr(rule, attr, value.strip())
        elif attr == "fail" or value is not None:
            setattr(rule, attr, value)
    await db.flush()
    out = _out(rule)
    await record_audit(
        db,
        principal=principal,
        action="validation_rule.updated",
        entity_type="validation_rule",
        entity_id=rule.code,
        before=before,
        after=out.model_dump(),
    )
    await standard.refresh_rules(db)
    return out


@router.post(
    "/admin/validation-rules/{code}/test",
    response_model=RuleDryRunOut,
    summary="Dry-run a validation rule on a workspace without saving",
    responses={404: {"description": "Rule or workspace not found"}},
)
async def test_validation_rule(code: str, payload: RuleDryRunIn, _: RuleManager, db: PlatformDB) -> RuleDryRunOut:
    rule = await db.get(ValidationRule, code)
    if rule is None:
        raise ProblemError(404, "Validation rule not found.")
    tenant = await db.get(Tenant, payload.tenant_id)
    if tenant is None:
        raise ProblemError(404, "Workspace not found.")
    markets = [c.upper() for c in (tenant.countries or [])]
    async with tenant_session(tenant.id) as tdb:
        products = await catalog.all_products(tdb)
    findings = standard.test_single_rule(standard.rule_to_dict(rule), products, markets)
    return RuleDryRunOut(
        code=rule.code,
        tenant_id=tenant.id,
        findings_count=len(findings),
        findings=findings,
    )
