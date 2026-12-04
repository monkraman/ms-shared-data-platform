"""S3-compatible object storage (MinIO locally) and ``files`` table (tenant RLS, B7 T25)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from sqlalchemy import ForeignKey, Integer, String, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import Settings, get_settings
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.errors import ProblemError, invalid_field

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "text/csv",
        "text/plain",
        "application/json",
        "image/png",
        "image/jpeg",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)


class StoredFile(UUIDPrimaryKey, Timestamps, Base):
    """Tenant-scoped file metadata (object bytes live in S3/MinIO)."""

    __tablename__ = "files"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="evidence", nullable=False)
    linked_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    linked_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


def validate_upload(name: str, content_type: str, content_base64: str) -> bytes:
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise invalid_field("content_type", f"Unsupported file type: {content_type}.")
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except ValueError as exc:
        raise invalid_field("content_base64", "Invalid base64 payload.") from exc
    if not raw:
        raise invalid_field("content_base64", "File cannot be empty.")
    if len(raw) > MAX_FILE_BYTES:
        raise invalid_field("content_base64", f"File exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB limit.")
    if not name.strip():
        raise invalid_field("name", "File name is required.")
    return raw


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_key(secret: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _sign(("AWS4" + secret).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, "aws4_request")


def presigned_get_url(storage_key: str, *, expires: int = 900, settings: Settings | None = None) -> str | None:
    """Build an AWS SigV4 presigned GET URL for S3/MinIO, or None when S3 is not configured."""
    cfg = settings or get_settings()
    if not cfg.s3_endpoint_url or not cfg.aws_access_key_id or not cfg.aws_secret_access_key:
        return None
    parts = urlsplit(cfg.s3_endpoint_url.rstrip("/"))
    host = parts.netloc
    now = datetime.now(UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    scope = f"{date_stamp}/{cfg.s3_region}/s3/aws4_request"
    path = f"{parts.path}/{cfg.s3_bucket}/{quote(storage_key, safe='/')}"
    query_items = [
        ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
        ("X-Amz-Credential", f"{cfg.aws_access_key_id}/{scope}"),
        ("X-Amz-Date", amz_date),
        ("X-Amz-Expires", str(expires)),
        ("X-Amz-SignedHeaders", "host"),
    ]
    canonical_qs = "&".join(f"{k}={quote(v, safe='')}" for k, v in sorted(query_items))
    canonical_req = f"GET\n{path}\n{canonical_qs}\nhost:{host}\n\nhost\nUNSIGNED-PAYLOAD"
    string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical_req.encode()).hexdigest()}"
    sig = hmac.new(
        _sigv4_key(cfg.aws_secret_access_key, date_stamp, cfg.s3_region), string_to_sign.encode(), hashlib.sha256
    ).hexdigest()
    return f"{parts.scheme}://{host}{path}?{canonical_qs}&X-Amz-Signature={sig}"


async def put_object(storage_key: str, data: bytes, content_type: str, *, settings: Settings | None = None) -> None:
    """Upload bytes to S3/MinIO when configured (no-op in unit/CI tests without S3_ENDPOINT_URL)."""
    cfg = settings or get_settings()
    if not cfg.s3_endpoint_url or not cfg.aws_access_key_id or not cfg.aws_secret_access_key:
        return
    parts = urlsplit(cfg.s3_endpoint_url.rstrip("/"))
    host = parts.netloc
    now = datetime.now(UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(data).hexdigest()
    path = f"{parts.path}/{cfg.s3_bucket}/{quote(storage_key, safe='/')}"
    headers_canon = f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n"
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_req = f"PUT\n{path}\n\n{headers_canon}\n{signed_headers}\n{payload_hash}"
    scope = f"{date_stamp}/{cfg.s3_region}/s3/aws4_request"
    string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical_req.encode()).hexdigest()}"
    sig = hmac.new(
        _sigv4_key(cfg.aws_secret_access_key, date_stamp, cfg.s3_region), string_to_sign.encode(), hashlib.sha256
    ).hexdigest()
    auth = (
        f"AWS4-HMAC-SHA256 Credential={cfg.aws_access_key_id}/{scope}, SignedHeaders={signed_headers}, Signature={sig}"
    )
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.put(
            f"{parts.scheme}://{host}{path}",
            content=data,
            headers={
                "Content-Type": content_type,
                "x-amz-content-sha256": payload_hash,
                "x-amz-date": amz_date,
                "Authorization": auth,
            },
        )
        if resp.status_code >= 400:
            raise ProblemError(502, f"S3 returned {resp.status_code}.", title="Storage upload failed")


def serialize_file(f: StoredFile, *, include_url: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(f.id),
        "name": f.name,
        "content_type": f.content_type,
        "size": f.size,
        "sha256": f.sha256,
        "category": f.category,
        "linked_type": f.linked_type,
        "linked_id": f.linked_id,
        "uploaded_by": str(f.uploaded_by) if f.uploaded_by else None,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }
    if include_url:
        out["url"] = presigned_get_url(f.storage_key)
    return out


async def save_file(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    *,
    name: str,
    content_type: str,
    data: bytes,
    category: str = "evidence",
    linked_type: str | None = None,
    linked_id: str | None = None,
) -> StoredFile:
    fid = uuid.uuid4()
    safe_name = name.strip().replace("/", "_")
    storage_key = f"{tenant_id}/{fid}/{safe_name}"
    await put_object(storage_key, data, content_type)
    row = StoredFile(
        id=fid,
        tenant_id=tenant_id,
        name=safe_name,
        content_type=content_type,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=storage_key,
        category=category,
        linked_type=linked_type,
        linked_id=linked_id,
        uploaded_by=user_id,
    )
    db.add(row)
    await db.flush()
    return row


async def list_evidence(
    db: AsyncSession, *, category: str | None = None, linked_type: str | None = None, linked_id: str | None = None
) -> list[StoredFile]:
    stmt = select(StoredFile).order_by(StoredFile.created_at.desc())
    if category:
        stmt = stmt.where(StoredFile.category == category)
    if linked_type:
        stmt = stmt.where(StoredFile.linked_type == linked_type)
    if linked_id:
        stmt = stmt.where(StoredFile.linked_id == linked_id)
    return list((await db.scalars(stmt)).all())
