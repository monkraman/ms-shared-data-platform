"""API router: one module per screen or domain under app/api/v1."""

from fastapi import APIRouter, Depends

from app.api.v1 import (
    assessment_admin,
    auth,
    client,
    compliance,
    data_points,
    data_sources,
    gaps,
    health,
    home,
    horizon,
    horizon_admin,
    imports,
    insights,
    jobs,
    products,
    regimes_admin,
    users,
    validation,
    validation_rules,
    workspaces,
)
from app.catalog import catalogue
from app.modules import assessment_rules
from app.quality import standard

api_router = APIRouter(
    dependencies=[
        Depends(catalogue.ensure_fresh),
        Depends(standard.ensure_fresh_rules),
        Depends(assessment_rules.ensure_fresh),
    ]
)

api_router.include_router(health.router, prefix="", tags=["System Health"])
api_router.include_router(auth.router)  # screen 1
api_router.include_router(home.router)  # home: the workspace on one page
api_router.include_router(users.router)  # screen 9
api_router.include_router(workspaces.router)  # screen 2
api_router.include_router(data_points.router)  # screen 3
api_router.include_router(products.router)  # screen 4
api_router.include_router(imports.router)  # screen 5
api_router.include_router(gaps.router)  # screens 6-8
api_router.include_router(validation.router)  # data validation
api_router.include_router(validation_rules.router)  # validation rules admin (P0-3)
api_router.include_router(regimes_admin.router)  # regimes, rate sets and FX admin (P0-4)
api_router.include_router(horizon_admin.router)  # obligations and horizon milestones admin (P0-5)
api_router.include_router(assessment_admin.router)  # assessment rules admin (P0-6)
api_router.include_router(data_sources.router)  # screen 18
api_router.include_router(compliance.router)  # screens 12-13
api_router.include_router(insights.router)  # screen 14
api_router.include_router(horizon.router)  # horizon scanning
api_router.include_router(jobs.router)  # background job status
api_router.include_router(client.router)  # Traces client frontend
