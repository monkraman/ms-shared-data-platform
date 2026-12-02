"""Import every SQLAlchemy model so Alembic and the app see the full schema.

Add each new domain's models module here when a screen introduces tables.
"""

from app.catalog.models import Component, DataPoint, Field, Product, SalesLine
from app.catalog.partners import Partner
from app.client.models import ClientRecord
from app.core.audit import AuditEvent
from app.core.db import Base
from app.core.jobs import Job
from app.core.storage import StoredFile
from app.ingestion.models import DataSource, ImportBatch
from app.ingestion.writeback import WritebackItem
from app.modules.datasets import DatasetVersion
from app.modules.docs import DocRecord, DocShare
from app.modules.filings import Filing
from app.modules.models import ActionItem, ComplianceRisk, HorizonLeadClass, HorizonRequirement, Scenario
from app.modules.obligations import CalendarReminder, Obligation, WorkspaceObligation
from app.modules.registry import FxRate, RegimeRateSet, RegimeRow
from app.platform.models import LegalEntity, Membership, RefreshToken, Tenant, User
from app.quality.models import GapRule, GapState, ValidationRule
from app.quality.notifications import Notification
from app.quality.requests import DataRequest, DataRequestAnswer

__all__ = [
    "ActionItem",
    "ComplianceRisk",
    "HorizonLeadClass",
    "HorizonRequirement",
    "Scenario",
    "CalendarReminder",
    "DataRequest",
    "DataRequestAnswer",
    "DatasetVersion",
    "DocRecord",
    "DocShare",
    "Filing",
    "Notification",
    "Obligation",
    "WorkspaceObligation",
    "FxRate",
    "RegimeRateSet",
    "RegimeRow",
    "AuditEvent",
    "ClientRecord",
    "Base",
    "Component",
    "DataPoint",
    "Field",
    "DataSource",
    "GapRule",
    "GapState",
    "ValidationRule",
    "ImportBatch",
    "Job",
    "LegalEntity",
    "Membership",
    "Partner",
    "Product",
    "RefreshToken",
    "SalesLine",
    "StoredFile",
    "Tenant",
    "User",
    "WritebackItem",
]
