"""Business audit log.

Events are written through the `audit_append` database function inside the
caller's transaction, so an event exists if and only if the change committed.
The function chains each record to the previous one in the same organisation:
    hash = sha256(prev_hash || canonical_json(record))
"""
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuditLog

# Never written into audit before/after payloads.
SECRET_KEYS = {"password", "password_hash", "token", "refresh_token", "api_key", "secret", "credentials",
               "credentials_enc", "mfa_secret_enc", "client_secret", "access_token", "key"}


def scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[redacted]" if k.lower() in SECRET_KEYS else scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def canonical(record: dict) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)


def _record(**f) -> dict:
    return {
        "id": str(f["id"]), "chain_key": f["chain_key"], "org_id": str(f["org_id"]) if f["org_id"] else None,
        "occurred_at": f["occurred_at"].astimezone(UTC).isoformat(), "actor_type": f["actor_type"], "actor_id": f["actor_id"],
        "action": f["action"], "resource_type": f["resource_type"], "resource_id": f["resource_id"],
        "before": f["before"], "after": f["after"], "result": f["result"], "failure_reason": f["failure_reason"],
    }


class AuditContext:
    """Who is acting; built per request by the auth dependency."""

    def __init__(self, actor_type="system", actor_id=None, session_id=None, ip=None, user_agent=None,
                 correlation_id=None):
        self.actor_type, self.actor_id, self.session_id = actor_type, actor_id, session_id
        self.ip, self.user_agent, self.correlation_id = ip, user_agent, correlation_id


SYSTEM = AuditContext()


def record(db: Session, ctx: AuditContext, action: str, *, org_id=None, resource_type=None, resource_id=None,
           before=None, after=None, result="success", failure_reason=None) -> None:
    eid = uuid.uuid4()
    occurred = datetime.now(UTC)
    chain = str(org_id) if org_id else "platform"
    # Normalise through JSON so the hashed form equals what jsonb returns on verification.
    before = json.loads(json.dumps(scrub(before), default=str)) if before is not None else None
    after = json.loads(json.dumps(scrub(after), default=str)) if after is not None else None
    rec = _record(id=eid, chain_key=chain, org_id=org_id, occurred_at=occurred, actor_type=ctx.actor_type,
                  actor_id=str(ctx.actor_id) if ctx.actor_id else None, action=action, resource_type=resource_type,
                  resource_id=str(resource_id) if resource_id else None, before=before, after=after, result=result,
                  failure_reason=failure_reason)
    db.execute(
        text("""SELECT audit_append(:id, :chain, :org, :occ, :atype, :aid, :sid, :ip, :ua, :action, :rtype, :rid,
                CAST(:before AS jsonb), CAST(:after AS jsonb), :result, :failure, :corr, :canon)"""),
        {"id": eid, "chain": chain, "org": org_id, "occ": occurred, "atype": ctx.actor_type,
         "aid": rec["actor_id"], "sid": str(ctx.session_id) if ctx.session_id else None, "ip": ctx.ip,
         "ua": ctx.user_agent, "action": action, "rtype": resource_type, "rid": rec["resource_id"],
         "before": json.dumps(before, default=str) if before is not None else None,
         "after": json.dumps(after, default=str) if after is not None else None,
         "result": result, "failure": failure_reason, "corr": ctx.correlation_id, "canon": canonical(rec)},
    )


def verify_chain(db: Session, chain_key: str) -> dict:
    """Recompute every hash in a chain; returns the first broken sequence number, if any."""
    import hashlib

    rows = db.scalars(select(AuditLog).where(AuditLog.chain_key == chain_key).order_by(AuditLog.seq)).all()
    prev = "0" * 64
    for row in rows:
        rec = _record(id=row.id, chain_key=row.chain_key, org_id=row.org_id, occurred_at=row.occurred_at,
                      actor_type=row.actor_type, actor_id=row.actor_id, action=row.action,
                      resource_type=row.resource_type, resource_id=row.resource_id, before=row.before,
                      after=row.after, result=row.result, failure_reason=row.failure_reason)
        expected = hashlib.sha256((prev + canonical(rec)).encode()).hexdigest()
        if row.prev_hash != prev or row.hash != expected:
            return {"valid": False, "records": len(rows), "broken_at_seq": row.seq}
        prev = row.hash
    return {"valid": True, "records": len(rows), "head": prev}
