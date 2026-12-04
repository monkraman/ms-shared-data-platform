"""A workspace's records for the Traces frontend: one JSON document per area (tenant RLS)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey


class ClientRecord(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "client_records"
    __table_args__ = (UniqueConstraint("tenant_id", "area", name="uq_client_records_tenant_area"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # An area ("issues", "compliance", ...) or a saved store ("state:<its first name>", e.g. "state:dp-pages-v2").
    area: Mapped[str] = mapped_column(String(64), nullable=False)
    data: Mapped[Any] = mapped_column(JSONType, nullable=False)
    # Goes up by one on every save; a save that names an older version is refused (409).
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
