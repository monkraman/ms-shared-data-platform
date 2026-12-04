"""Assessment rules in the database (P0-6): RAM, PPWR recyclability grades and 2030 recycled content.

``assessment.rules()`` is read by sync code on every SKU; this module keeps its stored copy within 60 seconds
of the ``assessment_rules`` table (``ensure_fresh`` runs on every API request), and admin writes refresh it at
once. Without the table (unit tests without PostgreSQL) the shipped ``assessment.json`` is used.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import tenant_session
from app.modules import assessment
from app.modules.models import AssessmentRule

_logger = logging.getLogger(__name__)
_TTL_SECONDS = 60.0
_loaded_at: float | None = None
SECTIONS = ("ram", "ppwr_grade", "recycled_content")


def reset_cache() -> None:
    global _loaded_at
    _loaded_at = None
    assessment.use_stored(None)


async def refresh(db: AsyncSession) -> None:
    global _loaded_at
    rows = (await db.scalars(select(AssessmentRule))).all()
    assessment.use_stored({r.section: r.data for r in rows} or None)
    _loaded_at = time.monotonic()


async def ensure_fresh() -> None:
    if _loaded_at is not None and (time.monotonic() - _loaded_at) < _TTL_SECONDS:
        return
    try:
        async with tenant_session(None, platform_access=True) as db:
            await refresh(db)
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        _logger.debug("Assessment rules refresh skipped (using shipped rules): %s", exc)


def _pct(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100


def _strings(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)


def check(section: str, data: dict[str, Any]) -> dict[str, str]:
    """Problems per key; empty when the section can be saved. Keys must match the shipped section's, so
    the engine always finds what it reads."""
    shipped = assessment.shipped_rules()[section]
    problems: dict[str, str] = {}
    missing = sorted(set(shipped) - set(data))
    extra = sorted(set(data) - set(shipped))
    if missing:
        problems["data"] = f"Missing: {', '.join(missing)}."
    if extra:
        problems["data"] = f"Not used by the engine: {', '.join(extra)}."
    if problems:
        return problems
    for key, value in data.items():
        if key == "status":
            if value not in ("published", "indicative", "illustrative", "placeholder"):
                problems[key] = "Use published, indicative, illustrative or placeholder."
        elif key == "note":
            if not isinstance(value, str):
                problems[key] = "Text."
        elif key == "thresholds":
            ok = isinstance(value, list) and all(
                isinstance(t, list) and len(t) == 2 and t[0] in assessment.GRADES and _pct(t[1]) for t in value
            )
            if not ok or [t[0] for t in value] != list(assessment.GRADES):
                problems[key] = "One [grade, minimum %] per grade, A to E."
            elif any(a[1] <= b[1] for a, b in zip(value, value[1:], strict=False)):
                problems[key] = "Each grade needs a higher minimum than the next."
        elif key == "fails_2030":
            if not (isinstance(value, list) and set(value) <= set(assessment.GRADES)):
                problems[key] = "Grades from A to E."
        elif key == "cap_by_result":
            if not (isinstance(value, dict) and all(_pct(v) for v in value.values())):
                problems[key] = "Result → cap between 0 and 100."
        elif isinstance(shipped[key], list):
            if not _strings(value):
                problems[key] = "A list of names."
        elif isinstance(shipped[key], (int, float)) and not _pct(value):
            problems[key] = "A percentage between 0 and 100."
    if section == "ram" and not problems and data["red_below_main_share"] > data["amber_below_main_share"]:
        problems["red_below_main_share"] = "Must not be above the Amber share."
    return problems
