"""In-process cache of active data points and fields from the database masters.

Sync callers (validation, gap rules, import, products) read ``reference.fields()`` and
``reference.data_point(code)``. ``ensure_fresh()`` keeps this cache within 60 seconds of the
database on every API request and worker job, and admin writes call ``refresh(db)`` immediately.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.models import DataPoint, Field
from app.core.tenancy import tenant_session

_logger = logging.getLogger(__name__)
_TTL_SECONDS = 60.0
_fields: dict[str, dict[str, Any]] | None = None
_points: dict[str, dict[str, Any]] | None = None
_loaded_at: float = 0.0


def cached_fields() -> dict[str, dict[str, Any]] | None:
    return _fields


def cached_points() -> dict[str, dict[str, Any]] | None:
    return _points


def reset_cache() -> None:
    """Clear the in-process cache (for unit tests)."""
    global _fields, _points, _loaded_at
    _fields = None
    _points = None
    _loaded_at = 0.0


async def refresh(db: AsyncSession) -> None:
    """Reload active fields and data points from the database into the module cache."""
    global _fields, _points, _loaded_at
    field_rows = (await db.scalars(select(Field).where(Field.active.is_(True)).order_by(Field.key))).all()
    point_rows = (await db.scalars(select(DataPoint).where(DataPoint.active.is_(True)).order_by(DataPoint.code))).all()
    _fields = {
        f.key: {
            "label": f.label,
            "dp": f.dp,
            "level": f.level,
            "type": f.type,
            "allowed": f.allowed,
        }
        for f in field_rows
    }
    _points = {
        d.code: {
            "code": d.code,
            "name": d.name,
            "description": d.description,
            "source": d.source,
            "system_field": d.system_field,
            "outputs": list(d.outputs),
            "countries": list(d.countries),
            "applies_from": d.applies_from,
            "active": d.active,
        }
        for d in point_rows
    }
    _loaded_at = time.monotonic()


async def ensure_fresh() -> None:
    """Refresh the cache if it has not been loaded yet or is older than 60 seconds."""
    if _fields is not None and _points is not None and (time.monotonic() - _loaded_at) < _TTL_SECONDS:
        return
    try:
        async with tenant_session(None, platform_access=True) as db:
            await refresh(db)
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        # Non-DB unit tests (e.g. test_health.py) run without PostgreSQL; reference.py falls back to JSON.
        _logger.debug("Catalogue cache refresh skipped (falling back to JSON): %s", exc)
