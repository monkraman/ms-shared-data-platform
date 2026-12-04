"""Reading and saving a workspace's client records (runs inside the tenant's RLS session)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.client.areas import FIRST_NAMES, store_name
from app.client.models import ClientRecord
from app.core.audit import record_audit
from app.core.auth import Principal
from app.core.errors import ProblemError


def state_key(store: str) -> str:
    """Where a store is kept: under its first name, so renaming a store moves no data."""
    name = store_name(store)
    return f"state:{FIRST_NAMES.get(name, name)}"


async def load(db: AsyncSession, keys: list[str]) -> dict[str, ClientRecord]:
    if not keys:
        return {}
    rows = await db.scalars(select(ClientRecord).where(ClientRecord.area.in_(keys)))
    return {r.area: r for r in rows}


async def save(
    db: AsyncSession,
    principal: Principal | None,
    tenant_id: uuid.UUID,
    key: str,
    data: Any,
    *,
    version: int | None = None,
    actor_email: str | None = None,
) -> ClientRecord:
    """Replace one area or store. ``version`` (the one the caller read) guards against overwriting
    someone else's newer save; leave it out to save regardless."""
    row = await db.scalar(select(ClientRecord).where(ClientRecord.area == key))
    if row is not None and version is not None and version != row.version:
        raise ProblemError(
            409,
            f"{key} was saved by someone else (version {row.version}, you sent {version}). Load it again and retry.",
            extra={"version": row.version},
        )
    if row is None:
        row = ClientRecord(tenant_id=tenant_id, area=key, data=data, version=1)
        db.add(row)
    else:
        row.data = data
        row.version += 1
    row.updated_by = principal.user_id if principal else None
    await db.flush()
    await record_audit(
        db,
        action="client_record.saved",
        entity_type="client_record",
        entity_id=key,
        principal=principal,
        tenant_id=tenant_id,
        actor_email=actor_email,
        after={"version": row.version, "keys": sorted(data) if isinstance(data, dict) else None},
    )
    return row
