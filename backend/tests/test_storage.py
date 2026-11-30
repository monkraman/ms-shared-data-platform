"""File storage validation and SigV4 presigned URL tests (no database needed)."""

from __future__ import annotations

import base64

import pytest

from app.core.config import Settings
from app.core.errors import ProblemError
from app.core.storage import MAX_FILE_BYTES, presigned_get_url, validate_upload


def test_validate_upload_limits_and_types() -> None:
    good = base64.b64encode(b"%PDF-1.4\nhello").decode()
    assert validate_upload("spec.pdf", "application/pdf", good) == b"%PDF-1.4\nhello"

    with pytest.raises(ProblemError):
        validate_upload("bad.exe", "application/x-msdownload", good)

    with pytest.raises(ProblemError):
        validate_upload("empty.pdf", "application/pdf", "")

    too_big = base64.b64encode(b"x" * (MAX_FILE_BYTES + 1)).decode()
    with pytest.raises(ProblemError):
        validate_upload("huge.pdf", "application/pdf", too_big)


def test_presigned_get_url_sigv4() -> None:
    cfg = Settings(
        s3_endpoint_url="http://minio:9000",
        s3_bucket="compliance-hub-local",
        aws_access_key_id="minio_local",
        aws_secret_access_key="minio_local_secret",
    )
    url = presigned_get_url("tenant-1/file-1/spec.pdf", expires=300, settings=cfg)
    assert url is not None
    assert url.startswith("http://minio:9000/compliance-hub-local/tenant-1/file-1/spec.pdf?")
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in url
    assert "X-Amz-Signature=" in url
    assert presigned_get_url("tenant-1/file-1/spec.pdf", settings=Settings()) is None
