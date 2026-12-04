"""Platform admin for the per-SKU assessment rules (P0-6): RAM rating, PPWR recyclability grades and the 2030
recycled-content targets. Each section is saved whole; the engine reads the new values within a minute on
every worker and at once on this one."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.core.audit import record_audit
from app.core.auth import PlatformDB, Principal, require_permission
from app.core.errors import invalid_fields
from app.core.permissions import Perm
from app.modules import assessment, assessment_rules
from app.modules.models import AssessmentRule

router = APIRouter(tags=["Assessment rules admin"])

RuleManager = Annotated[Principal, Depends(require_permission(Perm.PLATFORM_RULES_MANAGE))]
Section = Literal["ram", "ppwr_grade", "recycled_content"]


class AssessmentSection(BaseModel):
    section: str
    data: dict[str, Any]


@router.get("/admin/assessment-rules", response_model=list[AssessmentSection], summary="Assessment rules")
async def list_assessment_rules(_: RuleManager, db: PlatformDB) -> list[AssessmentSection]:
    stored = {r.section: r.data for r in (await db.scalars(select(AssessmentRule))).all()}
    current = {**assessment.shipped_rules(), **stored}
    return [AssessmentSection(section=s, data=current[s]) for s in assessment_rules.SECTIONS]


@router.put(
    "/admin/assessment-rules/{section}",
    response_model=AssessmentSection,
    summary="Save one section of the assessment rules",
    description="Send the whole section with the same keys as `GET` returns. Thresholds are percentages.",
    responses={422: {"description": "Validation error, per key"}},
)
async def put_assessment_rules(
    section: Section, payload: dict[str, Any], principal: RuleManager, db: PlatformDB
) -> AssessmentSection:
    problems = assessment_rules.check(section, payload)
    if problems:
        raise invalid_fields(problems)
    row = await db.get(AssessmentRule, section)
    before = row.data if row else assessment.shipped_rules()[section]
    if row is None:
        row = AssessmentRule(section=section, data=payload)
        db.add(row)
    else:
        row.data = payload
    await db.flush()
    await record_audit(
        db,
        principal=principal,
        action="assessment_rules.updated",
        entity_type="assessment_rules",
        entity_id=section,
        before=before,
        after=payload,
    )
    await assessment_rules.refresh(db)
    return AssessmentSection(section=section, data=payload)
