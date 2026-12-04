"""Evidence object storage (local filesystem or S3) with SHA-256 integrity.

Objects live at {org_id}/{scan_id or 'manual'}/{evidence_id}. The hash is
computed at write and re-checked on every read; a mismatch is reported to the
caller, which blocks the download and raises a security incident.
"""
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Evidence, Organization


class IntegrityError(Exception):
    pass


class Missing(Exception):
    """The evidence record exists but its file is gone (e.g. a server without permanent storage restarted)."""


def _s3():
    import boto3

    s = get_settings()
    # endpoint_url lets S3-compatible stores (Cloudflare R2, MinIO, Backblaze B2) be used.
    if s.s3_endpoint_url:
        from botocore.config import Config

        return boto3.client("s3", region_name=s.s3_region or "auto", endpoint_url=s.s3_endpoint_url,
                            config=Config(s3={"addressing_style": "path"}))
    return boto3.client("s3", region_name=s.s3_region)


def _key(org_id, scan_id, evidence_id) -> str:
    return f"{org_id}/{scan_id or 'manual'}/{evidence_id}"


def _put(key: str, data: bytes, content_type: str) -> None:
    s = get_settings()
    if s.evidence_backend == "s3":
        extra = {"ServerSideEncryption": "aws:kms"} if not s.s3_endpoint_url else {}
        _s3().put_object(Bucket=s.s3_bucket, Key=key, Body=data, ContentType=content_type, **extra)
        return
    path = Path(s.evidence_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _get(key: str) -> bytes:
    s = get_settings()
    if s.evidence_backend == "s3":
        return _s3().get_object(Bucket=s.s3_bucket, Key=key)["Body"].read()
    return (Path(s.evidence_dir) / key).read_bytes()


def store(db: Session, *, org_id, scan_id, evidence_type: str, data: bytes, content_type: str, source: str = "scanner",
          url: str | None = None, meta: dict | None = None, captured_by=None, masked: bool = True) -> Evidence:
    eid = uuid.uuid4()
    key = _key(org_id, scan_id, eid)
    _put(key, data, content_type)
    org = db.get(Organization, org_id)
    ev = Evidence(id=eid, org_id=org_id, scan_id=scan_id, evidence_type=evidence_type, source=source, url=url,
                  sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), content_type=content_type,
                  storage_key=key, masked=masked, meta=meta or {}, captured_by=captured_by,
                  retention_until=datetime.now(UTC) + timedelta(days=30 * (org.retention_months if org else 24)))
    db.add(ev)
    db.flush()
    return ev


def _read(key: str) -> bytes | None:
    try:
        return _get(key)
    except FileNotFoundError:
        return None
    except Exception as e:  # S3 (botocore ClientError): a missing object reports NoSuchKey / 404
        code = (getattr(e, "response", None) or {}).get("Error", {}).get("Code")
        if code in ("NoSuchKey", "404", "NotFound"):
            return None
        raise


def read_verified(ev: Evidence) -> bytes:
    data = _read(ev.storage_key)
    if data is None:
        # Demo data is rebuilt from the copies shipped with the app (matched by SHA-256, so the bytes are identical).
        from app.demo.restore import blob_for

        data = blob_for(ev.sha256)
        if data is None:
            raise Missing(str(ev.id))
        _put(ev.storage_key, data, ev.content_type)
    if hashlib.sha256(data).hexdigest() != ev.sha256:
        raise IntegrityError(f"evidence {ev.id} failed integrity check")
    return data
