"""Load seed data through the repositories: ``python -m app.seed demo`` (then ``khc``).

Fixtures live in ``seeds/<name>/``: ``platform.json`` (workspaces and users) and/or
``catalogue.json`` (one workspace's products, components, sales lines and partners; the
``khc`` catalogue is built from the Traces frontend by ``scripts/make_khc_seed.mjs``) and/or
``records.json`` (that workspace's records for the Traces screens: gaps, flags, obligations, ...;
built by ``scripts/make_traces_data.mjs``) and/or ``regimes.json`` (the regime registry: regimes, dated
rates, FX; ``python -m app.seed regimes``).
Running it twice is safe (it updates in place).
Passwords: SEED_PASSWORD if set, otherwise one random password printed once.
Never run the demo seed against production.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select

import app.models  # noqa: F401
from app.catalog import service as catalog
from app.catalog.partners import Partner
from app.client import service as client_records
from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.tenancy import tenant_session
from app.modules import actions as actions_mod
from app.modules import filings as filings_mod
from app.modules import horizon as horizon_mod
from app.modules import obligations as ob_mod
from app.modules import registry
from app.modules.models import ActionItem, ComplianceRisk, HorizonLeadClass, HorizonRequirement
from app.platform import repository as repo
from app.platform.models import LegalEntity, TenantRole, TenantStatus
from app.platform.passwords import hash_password
from app.quality.requests import DataRequest, create_request

SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"


async def load_catalogue(name: str) -> dict[str, int]:
    """Products and partners of one workspace. Safe to run again: it updates in place."""
    fixture = json.loads((SEEDS_DIR / name / "catalogue.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, fixture["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {fixture['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for p in fixture["partners"]:
            row = await session.scalar(select(Partner).where(Partner.kind == p["kind"], Partner.code == p["code"]))
            if row is None:
                row = Partner(tenant_id=tenant_id, kind=p["kind"], code=p["code"], name=p["name"])
                session.add(row)
            row.name, row.country, row.city, row.details = p["name"], p["country"], p["city"], p["details"]
        for p in fixture["products"]:
            await catalog.upsert(
                session,
                tenant_id,
                p["sku"],
                product_fields=p["product_fields"],
                passport_fields=p["passport_fields"],
                components=[dict(c) for c in p["components"]],
                sales=[dict(s) for s in p["sales"]],
                source="manual",
            )
        await record_audit(
            session,
            action="seed.catalogue_loaded",
            entity_type="seed",
            entity_id=name,
            actor_email="seed-cli",
            after={"products": len(fixture["products"]), "partners": len(fixture["partners"])},
        )
    return {"products": len(fixture["products"]), "partners": len(fixture["partners"])}


async def load_records(name: str) -> dict[str, int]:
    """A workspace's records for the Traces screens, one per area. Safe to run again: it replaces them."""
    fixture = json.loads((SEEDS_DIR / name / "records.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, fixture["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {fixture['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for area, data in fixture["records"].items():
            await client_records.save(session, None, tenant_id, area, data, actor_email="seed-cli")
    return {"records": len(fixture["records"])}


async def load_requests(name: str) -> dict[str, int]:
    """Seed data requests for a workspace (idempotent by target_type, target, kind)."""
    fixture = json.loads((SEEDS_DIR / name / "requests.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, fixture["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {fixture['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for item in fixture["requests"]:
            row = await session.scalar(
                select(DataRequest).where(
                    DataRequest.target_type == item["target_type"],
                    DataRequest.target == item["target"],
                    DataRequest.kind == item["kind"],
                )
            )
            if row is None:
                await create_request(
                    session,
                    tenant_id,
                    target_type=item["target_type"],
                    target=item["target"],
                    kind=item["kind"],
                    items=item["items"],
                )
            else:
                row.items = item["items"]
    return {"requests": len(fixture["requests"])}


async def load_setup(name: str) -> dict[str, int]:
    """Apply setup defaults (entities, markets, team metadata) onto real tables."""
    fixture = json.loads((SEEDS_DIR / name / "setup.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, fixture["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {fixture['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        if fixture.get("company"):
            tenant.name = fixture["company"]
        if fixture.get("markets"):
            tenant.countries = list(fixture["markets"])
        by_country = {e.country: e for e in tenant.legal_entities}
        for cc, ent in (fixture.get("entities") or {}).items():
            row = by_country.get(cc)
            if row is None:
                row = LegalEntity(tenant_id=tenant.id, country=cc, name=ent["name"])
                session.add(row)
                tenant.legal_entities.append(row)
            row.name = ent.get("name", row.name)
            row.producer_role = ent.get("role", row.producer_role)
            row.registration_number = ent.get("reg", row.registration_number)
            row.company_size = ent.get("size", row.company_size)
        from app.client.setup import load_members

        members = await load_members(session, tenant.id)
        by_email = {u.email.lower(): m for m, u in members}
        for person in fixture.get("team") or []:
            m = by_email.get(person["email"].lower())
            if m is None:
                continue
            m.title = person.get("title", m.title)
            m.owns = person.get("owns", m.owns)
            m.data_owner = list(person.get("data_owner") or [])
            m.countries = list(person.get("countries") or [])
            m.focus = person.get("focus", m.focus)
            m.covers = list(person.get("covers") or [])
    return {"setup_entities": len(fixture.get("entities") or {})}


async def load_actions(name: str) -> dict[str, int]:
    """Seed starting action tracker items from ``records.json`` (idempotent by recommendation_id)."""
    raw = json.loads((SEEDS_DIR / name / "records.json").read_text(encoding="utf-8"))
    insights_data = raw.get("insights") or {}
    start_actions = insights_data.get("startActions") or []
    if not start_actions:
        return {}
    recs_by_id = {r["id"]: r for r in insights_data.get("recs") or [] if r.get("id")}
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, raw["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {raw['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for rec in start_actions:
            row = await session.scalar(select(ActionItem).where(ActionItem.recommendation_id == rec["id"]))
            if row is None:
                row = ActionItem(tenant_id=tenant_id, title="", detail="")
                session.add(row)
            actions_mod.apply_seed_record(row, rec, recs_by_id.get(rec["id"]))
    return {"actions": len(start_actions)}


async def load_horizon_lead(name: str) -> dict[str, int]:
    """Load platform-wide horizon lead classes (idempotent by id)."""
    raw = json.loads((SEEDS_DIR / name / "horizon_lead.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        for item in raw:
            row = await session.get(HorizonLeadClass, item["id"])
            if row is None:
                row = HorizonLeadClass(id=item["id"], label=item["label"], months=item["months"])
                session.add(row)
            row.label = item["label"]
            row.months = item["months"]
            row.owner = item.get("owner", "")
            row.client_action = item.get("client_action", "")
            row.tool_action = item.get("tool_action", "")
            row.done_when = item.get("done_when", "")
            row.why = item.get("why", "")
            row.color = item.get("color", "")
            row.sort_order = item.get("sort_order", 0)
    return {"horizon_lead_classes": len(raw)}


async def load_horizon_risk(name: str) -> dict[str, int]:
    """Load workspace horizon requirements and compliance risks (idempotent by code)."""
    raw = json.loads((SEEDS_DIR / name / "horizon_risk.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, raw["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {raw['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for h in raw.get("horizon", []):
            row = await session.scalar(select(HorizonRequirement).where(HorizonRequirement.code == h["id"]))
            if row is None:
                row = HorizonRequirement(tenant_id=tenant_id, code=h["id"], regime=h["regime"], title=h["title"])
                session.add(row)
            row.regime = h["regime"]
            row.title = h["title"]
            row.stage = h.get("stage", "Published")
            row.date_label = h.get("date", "")
            row.applies_on = horizon_mod.parse_date(h.get("date"))
            row.needs = list(h.get("needs") or [])
            row.dps = list(h.get("dps") or [])
            row.affects = list(h.get("affects") or [])
            row.summary = h.get("summary", "")
            row.source = h.get("source", "")
            row.means = list(h.get("means") or [])
            row.outlook = dict(h.get("outlook") or {})
        for k in raw.get("risks", []):
            rrow = await session.scalar(select(ComplianceRisk).where(ComplianceRisk.code == k["id"]))
            if rrow is None:
                rrow = ComplianceRisk(tenant_id=tenant_id, code=k["id"], obligation_code=k["ob"])
                session.add(rrow)
            rrow.obligation_code = k["ob"]
            rrow.level = k.get("level", "soon")
            rrow.certainty = k.get("certainty", "In force")
            rrow.impact_if_ignored = k.get("if", "")
            rrow.why = k.get("why", "")
            rrow.packs = k.get("packs", "")
            rrow.action_text = k.get("do", "")
            rrow.owner = k.get("owner", "")
            rrow.due_date = date.fromisoformat(k["due"]) if k.get("due") else None
            rrow.link_to = k.get("to", "")
    return {"horizon_requirements": len(raw.get("horizon", [])), "compliance_risks": len(raw.get("risks", []))}


async def load_filings(name: str) -> dict[str, int]:
    """Seed historical filings for a workspace (idempotent by title + period)."""
    raw = json.loads((SEEDS_DIR / name / "filings.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, raw["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {raw['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for item in raw["filings"]:
            row = await session.scalar(
                select(filings_mod.Filing).where(
                    filings_mod.Filing.title == item["title"],
                    filings_mod.Filing.period == item["period"],
                )
            )
            if row is None:
                row = filings_mod.Filing(tenant_id=tenant_id, title=item["title"], period=item["period"])
                session.add(row)
            row.obligation_id = item.get("obligation_id")
            row.due_date = date.fromisoformat(item["due"]) if item.get("due") else None
            row.submitted_by_name = item.get("by", "")
            row.submitted_at = datetime.fromisoformat(item["filed"]).replace(tzinfo=UTC) if item.get("filed") else None
            row.receipt = item.get("receipt", "")
            row.invoice = item.get("invoice", "")
            row.status = item.get("status", "submitted")
            row.note = item.get("note", "")
    return {"filings": len(raw["filings"])}


async def load_obligations(name: str) -> dict[str, int]:
    """Load platform obligations (list) or workspace obligations (dict with tenant)."""
    raw = json.loads((SEEDS_DIR / name / "obligations.json").read_text(encoding="utf-8"))
    if isinstance(raw, list):
        async with tenant_session(None, platform_access=True) as session:
            n = await ob_mod.store_platform(session, raw)
        return {"obligations": n}
    async with tenant_session(None, platform_access=True) as session:
        tenant = await repo.get_tenant_by_slug(session, raw["tenant"])
        if tenant is None:
            raise SystemExit(f"Workspace {raw['tenant']!r} does not exist; run `python -m app.seed demo` first.")
        tenant_id = tenant.id
    async with tenant_session(tenant_id) as session:
        for item in raw["obligations"]:
            due = date.fromisoformat(item["date"])
            row = await session.scalar(
                select(ob_mod.WorkspaceObligation).where(
                    ob_mod.WorkspaceObligation.obligation_id == item["id"],
                    ob_mod.WorkspaceObligation.due_date == due,
                )
            )
            if row is None:
                row = ob_mod.WorkspaceObligation(
                    tenant_id=tenant_id,
                    obligation_id=item["id"],
                    due_date=due,
                )
                session.add(row)
            row.owner = item.get("owner", "")
            row.status = item.get("status", "Scheduled")
            row.tone = item.get("tone", "grey")
            row.pct = int(item.get("pct", 0))
            row.title_override = item.get("title_override")
            row.last_filed = item.get("last")
    return {"workspace_obligations": len(raw["obligations"])}


async def load_regimes(name: str) -> dict[str, int]:
    """The regime registry (platform data): regimes, dated rate sets, FX rates. Safe to run again."""
    fixture = json.loads((SEEDS_DIR / name / "regimes.json").read_text(encoding="utf-8"))
    async with tenant_session(None, platform_access=True) as session:
        counts = await registry.store(session, fixture)
        await record_audit(
            session,
            action="seed.regimes_loaded",
            entity_type="seed",
            entity_id=name,
            actor_email="seed-cli",
            after=counts,
        )
    return counts


async def seed(name: str, password: str) -> dict[str, int]:
    fixture = json.loads((SEEDS_DIR / name / "platform.json").read_text(encoding="utf-8"))
    password_hash = hash_password(password)
    async with tenant_session(None, platform_access=True) as session:
        tenants = {}
        for t in fixture["tenants"]:
            tenant = await repo.upsert_tenant(
                session, slug=t["slug"], name=t["name"], status=TenantStatus(t.get("status", "active"))
            )
            tenant.sector = t.get("sector", tenant.sector or "Other")
            tenant.brand_color = t.get("brand_color", tenant.brand_color or "#1b3c6d")
            tenant.logo_url = t.get("logo_url")
            tenant.countries = t.get("countries", [])
            tenant.modules = t.get("modules", [])
            await session.refresh(tenant, ["legal_entities"])
            tenant.legal_entities = [LegalEntity(**e) for e in t.get("legal_entities", [])]
            tenants[t["slug"]] = tenant
        for u in fixture["users"]:
            user = await repo.upsert_user(
                session,
                email=u["email"],
                full_name=u["full_name"],
                is_platform_admin=u.get("is_platform_admin", False),
                password_hash=password_hash,
            )
            for m in u.get("memberships", []):
                await repo.ensure_membership(
                    session, tenant_id=tenants[m["tenant"]].id, user_id=user.id, role=TenantRole(m["role"])
                )
        await record_audit(
            session,
            action="seed.loaded",
            entity_type="seed",
            entity_id=name,
            actor_email="seed-cli",
            after={"tenants": len(fixture["tenants"]), "users": len(fixture["users"])},
        )
    return {"tenants": len(fixture["tenants"]), "users": len(fixture["users"])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(p.name for p in SEEDS_DIR.iterdir() if p.is_dir()))
    args = parser.parse_args()

    if get_settings().app_env == "production" and args.name == "demo":
        raise SystemExit("Refusing to load demo seed data with APP_ENV=production.")

    password = os.environ.get("SEED_PASSWORD")
    generated = password is None
    password = password or secrets.token_urlsafe(12)

    folder = SEEDS_DIR / args.name

    async def run() -> dict[str, int]:
        counts: dict[str, int] = {}
        try:
            if (folder / "platform.json").exists():
                counts |= await seed(args.name, password)
            if (folder / "regimes.json").exists():
                counts |= await load_regimes(args.name)
            if (folder / "catalogue.json").exists():
                counts |= await load_catalogue(args.name)
            if (folder / "records.json").exists():
                counts |= await load_records(args.name)
                counts |= await load_actions(args.name)
            if (folder / "requests.json").exists():
                counts |= await load_requests(args.name)
            if (folder / "setup.json").exists():
                counts |= await load_setup(args.name)
            if (folder / "obligations.json").exists():
                counts |= await load_obligations(args.name)
            if (folder / "filings.json").exists():
                counts |= await load_filings(args.name)
            if (folder / "horizon_lead.json").exists():
                counts |= await load_horizon_lead(args.name)
            if (folder / "horizon_risk.json").exists():
                counts |= await load_horizon_risk(args.name)
            return counts
        finally:
            await dispose_engine()

    # psycopg's async mode cannot use Windows' default (Proactor) event loop.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    counts = asyncio.run(run(), loop_factory=loop_factory)
    print(f"Seed '{args.name}' loaded: " + ", ".join(f"{v} {k}" for k, v in counts.items()) + ".")
    if generated and "users" in counts:
        print(f"Password for every seeded user (shown once): {password}")


if __name__ == "__main__":
    main()
