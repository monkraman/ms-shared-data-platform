"""A client's partners: the suppliers who make its packaging and its own factories (plants).

Tenant data with row-level security. Components point at a supplier by its ``code``
(``supplier_id``, DP43); products point at the plant that fills them.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey


class Partner(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "partners"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "code", name="uq_partners_tenant_kind_code"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # supplier | plant
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    country: Mapped[str] = mapped_column(String(2), default="", nullable=False)
    city: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    # Contact person, sites (with their GLN), grade and the like; free-form per client.
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
