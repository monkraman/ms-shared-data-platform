"""Workspace setup read/write over real tables (``tenants``, ``legal_entities``, ``memberships``).

Replaces the ``setup`` JSON record in ``client_records`` (B6 T20).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.auth import Principal
from app.core.errors import ProblemError
from app.core.permissions import Perm
from app.platform.models import LegalEntity, Membership, Tenant, TenantRole, User

_ROLE_TO_ACCESS = {
    TenantRole.ORG_ADMIN: "Super admin",
    TenantRole.ADMIN: "Admin",
    TenantRole.CONSULTANT: "Admin",
    TenantRole.ANALYST: "Manager",
    TenantRole.VIEWER: "Viewer",
}
_ACCESS_TO_ROLE = {
    "Super admin": TenantRole.ORG_ADMIN,
    "Admin": TenantRole.ADMIN,
    "Manager": TenantRole.ANALYST,
    "Viewer": TenantRole.VIEWER,
}
_ADMIN_ROLES = {TenantRole.ORG_ADMIN, TenantRole.ADMIN}


def serialize_setup(tenant: Tenant, members: list[tuple[Membership, User]]) -> dict[str, Any]:
    entities = {
        e.country: {
            "id": str(e.id),
            "name": e.name,
            "role": e.producer_role,
            "reg": e.registration_number,
            "size": e.company_size,
            "reporting_year": e.reporting_year,
            "turnover_gbp": e.turnover_gbp,
        }
        for e in tenant.legal_entities
    }
    team = [
        {
            "id": str(u.id),
            "name": u.full_name,
            "email": u.email,
            "title": m.title,
            "owns": m.owns,
            "access": _ROLE_TO_ACCESS.get(m.role, "Manager"),
            "role": m.role.value,
            "data_owner": list(m.data_owner or []),
            "countries": list(m.countries or []),
            "focus": m.focus,
            "covers": list(m.covers or []),
        }
        for m, u in members
    ]
    return {
        "company": tenant.name,
        "slug": tenant.slug,
        "sector": tenant.sector,
        "brand_color": tenant.brand_color,
        "logo_url": tenant.logo_url,
        "markets": list(tenant.countries),
        "modules": list(tenant.modules),
        "horizon_lead_months": tenant.horizon_lead_months,
        "doc_signatory": tenant.doc_signatory,
        "entities": entities,
        "team": team,
    }


async def load_members(db: AsyncSession, tenant_id: Any) -> list[tuple[Membership, User]]:
    stmt = (
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant_id)
        .order_by(User.full_name)
    )
    return [(m, u) for m, u in (await db.execute(stmt)).all()]


def _role_from_entry(entry: dict[str, Any]) -> TenantRole | None:
    if "role" in entry and entry["role"] in {r.value for r in TenantRole}:
        return TenantRole(entry["role"])
    if "access" in entry and entry["access"] in _ACCESS_TO_ROLE:
        return _ACCESS_TO_ROLE[entry["access"]]
    return None


async def update_setup(
    db: AsyncSession,
    principal: Principal,
    tenant: Tenant,
    body: dict[str, Any],
) -> dict[str, Any]:
    members = await load_members(db, tenant.id)
    before = serialize_setup(tenant, members)

    if body.get("company"):
        tenant.name = str(body["company"]).strip()
    if "sector" in body and body["sector"] is not None:
        tenant.sector = str(body["sector"]).strip()
    if "brand_color" in body and body["brand_color"] is not None:
        tenant.brand_color = str(body["brand_color"]).strip()
    if "logo_url" in body:
        tenant.logo_url = body["logo_url"]
    if "markets" in body and body["markets"] is not None:
        tenant.countries = [str(c).upper() for c in body["markets"]]
    if "modules" in body and body["modules"] is not None:
        tenant.modules = [str(m).upper() for m in body["modules"]]
    if "horizon_lead_months" in body and body["horizon_lead_months"] is not None:
        tenant.horizon_lead_months = int(body["horizon_lead_months"])
    if "doc_signatory" in body and body["doc_signatory"] is not None:
        tenant.doc_signatory = str(body["doc_signatory"]).strip()

    if "entities" in body and isinstance(body["entities"], dict):
        by_country = {e.country: e for e in tenant.legal_entities}
        for cc, ent in body["entities"].items():
            code = str(cc).upper()[:2]
            row = by_country.get(code)
            if row is None:
                row = LegalEntity(tenant_id=tenant.id, country=code, name=ent.get("name") or tenant.name)
                db.add(row)
                tenant.legal_entities.append(row)
            if "name" in ent and ent["name"] is not None:
                row.name = str(ent["name"]).strip()
            if "role" in ent and ent["role"] is not None:
                row.producer_role = str(ent["role"]).strip()
            if "reg" in ent and ent["reg"] is not None:
                row.registration_number = str(ent["reg"]).strip()
            if "size" in ent and ent["size"] is not None:
                row.company_size = str(ent["size"]).strip()
            if "reporting_year" in ent:
                row.reporting_year = ent["reporting_year"]
            if "turnover_gbp" in ent:
                row.turnover_gbp = ent["turnover_gbp"]

    if "team" in body and isinstance(body["team"], list):
        by_email = {u.email.lower(): m for m, u in members}
        by_id = {str(u.id): m for m, u in members}
        for entry in body["team"]:
            m = by_id.get(str(entry.get("id", ""))) or by_email.get(str(entry.get("email", "")).lower())
            if m is None:
                continue
            new_role = _role_from_entry(entry)
            if new_role is not None and new_role != m.role:
                if (m.role in _ADMIN_ROLES or new_role in _ADMIN_ROLES) and not principal.has(Perm.ADMINS_MANAGE):
                    raise ProblemError(
                        403,
                        "Only an org admin (admins.manage) may grant or remove admin roles.",
                        title="Permission denied",
                    )
                m.role = new_role
            if "title" in entry and entry["title"] is not None:
                m.title = str(entry["title"])
            if "owns" in entry and entry["owns"] is not None:
                m.owns = str(entry["owns"])
            if "data_owner" in entry and entry["data_owner"] is not None:
                m.data_owner = list(entry["data_owner"])
            if "countries" in entry and entry["countries"] is not None:
                m.countries = [str(c).upper() for c in entry["countries"]]
            if "focus" in entry and entry["focus"] is not None:
                m.focus = str(entry["focus"])
            if "covers" in entry and entry["covers"] is not None:
                m.covers = list(entry["covers"])

    await db.flush()
    after = serialize_setup(tenant, await load_members(db, tenant.id))
    await record_audit(
        db,
        principal=principal,
        action="setup.updated",
        entity_type="tenant",
        entity_id=tenant.id,
        before=before,
        after=after,
    )
    return after
