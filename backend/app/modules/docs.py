"""Declarations of Conformity (DoC) table and signing service (tenant RLS, B7 T26)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog.models import Product
from app.core.audit import JSONType
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.errors import ProblemError
from app.core.storage import save_file
from app.modules import ppwr_doc


class DocRecord(UUIDPrimaryKey, Timestamps, Base):
    """Issued or draft EU Declaration of Conformity per SKU (tenant RLS)."""

    __tablename__ = "docs"
    __table_args__ = (UniqueConstraint("tenant_id", "sku", name="uq_docs_tenant_sku"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)  # draft | ready | issued
    lang: Mapped[str] = mapped_column(String(4), default="en", nullable=False)
    reference: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    signatory: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    signed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    file_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("files.id", ondelete="SET NULL"))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)


def serialize_doc(product: Product, rec: DocRecord | None) -> dict[str, Any]:
    ready = ppwr_doc.readiness(product)
    status = (
        "issued" if (rec is not None and rec.status == "issued" and ready["status"] == "ready") else ready["status"]
    )
    return {
        "id": str(rec.id) if rec else None,
        "sku": product.sku,
        "product_name": ready["product_name"],
        "status": status,
        "reference": (rec.reference if rec and rec.reference else ready["reference"]),
        "version": rec.version if rec else 1,
        "lang": rec.lang if rec else "en",
        "signatory": rec.signatory if rec else "",
        "signed_at": rec.signed_at.isoformat() if rec and rec.signed_at else None,
        "file_id": str(rec.file_id) if rec and rec.file_id else None,
        "requirements": ready["requirements"],
        "missing_fields": ready["missing_fields"],
    }


async def list_docs(db: AsyncSession, products: list[Product]) -> list[dict[str, Any]]:
    by_sku = {d.sku: d for d in (await db.scalars(select(DocRecord))).all()}
    return [serialize_doc(p, by_sku.get(p.sku)) for p in products]


async def sign_doc(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    product: Product,
    *,
    signatory: str,
    manufacturer_fallback: str,
    lang: ppwr_doc.Lang = "en",
) -> DocRecord:
    ready = ppwr_doc.readiness(product)
    if ready["status"] != "ready":
        raise ProblemError(
            422,
            f"Missing: {', '.join(ready['missing_fields'])}.",
            title="DoC is not ready to sign",
        )
    decl = ppwr_doc.declaration(product, lang, manufacturer_fallback)
    rec = await db.scalar(select(DocRecord).where(DocRecord.sku == product.sku))
    next_v = (rec.version + 1) if (rec and rec.status == "issued") else 1
    doc_bytes = json.dumps(decl, indent=2, ensure_ascii=False).encode("utf-8")
    stored = await save_file(
        db,
        tenant_id,
        user_id,
        name=f"doc-{product.sku}-v{next_v}-{lang}.json",
        content_type="application/json",
        data=doc_bytes,
        category="doc",
        linked_type="doc",
        linked_id=product.sku,
    )
    if rec is None:
        rec = DocRecord(tenant_id=tenant_id, sku=product.sku)
        db.add(rec)
    rec.status = "issued"
    rec.lang = lang
    rec.reference = decl["reference"]
    rec.version = next_v
    rec.signatory = signatory
    rec.signed_by = user_id
    rec.signed_at = datetime.now(UTC)
    rec.file_id = stored.id
    rec.snapshot = decl
    await db.flush()
    return rec


class DocShare(UUIDPrimaryKey, Timestamps, Base):
    """Record of an issued DoC shared with a customer or regulator (tenant RLS; no email sent yet)."""

    __tablename__ = "doc_shares"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    doc_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("docs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    sent_to: Mapped[str] = mapped_column(String(320), nullable=False)
    lang: Mapped[str] = mapped_column(String(4), default="en", nullable=False)
    file_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("files.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)


def serialize_share(s: DocShare) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "doc_id": str(s.doc_id),
        "requested_by": str(s.requested_by) if s.requested_by else None,
        "sent_to": s.sent_to,
        "lang": s.lang,
        "file_id": str(s.file_id) if s.file_id else None,
        "sent_at": s.sent_at.isoformat(),
        "note": s.note,
    }


async def share_doc(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    doc: DocRecord,
    *,
    sent_to: str,
    lang: str = "en",
    note: str = "",
) -> DocShare:
    if doc.status != "issued":
        raise ProblemError(409, "Sign and issue the DoC before sharing it.", title="DoC not issued")
    row = DocShare(
        tenant_id=tenant_id,
        doc_id=doc.id,
        requested_by=user_id,
        sent_to=sent_to.strip(),
        lang=lang,
        file_id=doc.file_id,
        sent_at=datetime.now(UTC),
        note=note.strip(),
    )
    db.add(row)
    await db.flush()
    return row


async def list_shares(db: AsyncSession) -> list[DocShare]:
    return list((await db.scalars(select(DocShare).order_by(DocShare.sent_at.desc()))).all())
