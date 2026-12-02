"""Per-organisation AI provider configuration. Secrets are write-only."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.ai.registry import PROVIDER_SPECS
from app.ai.service import test_config
from app.api.deps import OrgContext, get_db, require
from app.core import audit
from app.core.crypto import decrypt_json, encrypt_json
from app.models import AIProviderConfig, AIRun

router = APIRouter(tags=["ai"])


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str
    model: str = ""
    settings: dict = {}
    credentials: dict | None = None  # e.g. {"api_key": "..."}; never returned
    purposes: list[str] = ["classification", "explanation"]
    is_default: bool = False
    enabled: bool = True


class ProviderPatch(BaseModel):
    name: str | None = None
    model: str | None = None
    settings: dict | None = None
    credentials: dict | None = None
    purposes: list[str] | None = None
    is_default: bool | None = None
    enabled: bool | None = None


def _out(c: AIProviderConfig) -> dict:
    creds = decrypt_json(c.credentials_enc)
    return {"id": str(c.id), "name": c.name, "provider": c.provider, "provider_label": PROVIDER_SPECS[c.provider]["label"],
            "model": c.model, "settings": c.settings, "purposes": c.purposes, "is_default": c.is_default,
            "enabled": c.enabled, "has_credentials": bool(creds), "credential_fields": sorted(creds),
            "last_test_at": c.last_test_at, "last_test_ok": c.last_test_ok, "last_test_message": c.last_test_message}


def _validate(provider: str, settings: dict, purposes: list[str]):
    if provider not in PROVIDER_SPECS:
        raise HTTPException(422, f"provider must be one of {sorted(PROVIDER_SPECS)}")
    allowed = set(PROVIDER_SPECS[provider]["settings"]) | {"price_in_per_mtok", "price_out_per_mtok"}
    extra = set(settings) - allowed
    if extra:
        raise HTTPException(422, f"unknown settings for {provider}: {sorted(extra)}")
    if settings.get("auth") not in (None, "api_key", "entra"):
        raise HTTPException(422, "auth must be api_key or entra")
    if set(purposes) - {"classification", "explanation"}:
        raise HTTPException(422, "purposes may be classification and/or explanation")


def _clear_default(db, org_id, keep_id):
    for c in db.scalars(select(AIProviderConfig).where(AIProviderConfig.org_id == org_id,
                                                       AIProviderConfig.is_default.is_(True))):
        if c.id != keep_id:
            c.is_default = False


@router.get("/ai/providers")
def provider_catalog():
    return PROVIDER_SPECS


@router.get("/orgs/{org_id}/ai-providers")
def list_providers(ctx: OrgContext = Depends(require("ai.configure")), db: Session = Depends(get_db)):
    return [_out(c) for c in db.scalars(select(AIProviderConfig).where(AIProviderConfig.org_id == ctx.org_id)
                                        .order_by(AIProviderConfig.created_at))]


@router.post("/orgs/{org_id}/ai-providers", status_code=201)
def create_provider(body: ProviderIn, ctx: OrgContext = Depends(require("ai.configure")), db: Session = Depends(get_db)):
    _validate(body.provider, body.settings, body.purposes)
    model = body.model or PROVIDER_SPECS[body.provider].get("default_model", "")
    if not model:
        raise HTTPException(422, f"model is required for {body.provider} ({PROVIDER_SPECS[body.provider]['model_hint']})")
    c = AIProviderConfig(org_id=ctx.org_id, name=body.name, provider=body.provider, model=model,
                         settings=body.settings, purposes=body.purposes, enabled=body.enabled,
                         credentials_enc=encrypt_json(body.credentials) if body.credentials else None)
    first = not db.scalar(select(func.count()).select_from(AIProviderConfig).where(AIProviderConfig.org_id == ctx.org_id))
    c.is_default = body.is_default or first
    db.add(c)
    db.flush()
    if c.is_default:
        _clear_default(db, ctx.org_id, c.id)
    audit.record(db, ctx.audit, "integration.ai_provider_added", org_id=ctx.org_id, resource_type="ai_provider",
                 resource_id=c.id, after={"provider": c.provider, "model": c.model, "settings": c.settings})
    return _out(c)


@router.patch("/orgs/{org_id}/ai-providers/{cid}")
def update_provider(cid: uuid.UUID, body: ProviderPatch, ctx: OrgContext = Depends(require("ai.configure")),
                    db: Session = Depends(get_db)):
    c = db.get(AIProviderConfig, cid)
    if not c or c.org_id != ctx.org_id:
        raise HTTPException(404, "provider config not found")
    changes = body.model_dump(exclude_unset=True)
    _validate(c.provider, changes.get("settings", c.settings), changes.get("purposes", c.purposes))
    before = {k: getattr(c, k) for k in changes if k != "credentials"}
    if "credentials" in changes:
        c.credentials_enc = encrypt_json(changes.pop("credentials")) if body.credentials else None
    for k, v in changes.items():
        setattr(c, k, v)
    if c.is_default:
        _clear_default(db, ctx.org_id, c.id)
    audit.record(db, ctx.audit, "integration.ai_provider_updated", org_id=ctx.org_id, resource_type="ai_provider",
                 resource_id=c.id, before=before, after={k: v for k, v in changes.items()})
    return _out(c)


@router.delete("/orgs/{org_id}/ai-providers/{cid}")
def delete_provider(cid: uuid.UUID, ctx: OrgContext = Depends(require("ai.configure")), db: Session = Depends(get_db)):
    c = db.get(AIProviderConfig, cid)
    if not c or c.org_id != ctx.org_id:
        raise HTTPException(404, "provider config not found")
    db.delete(c)
    audit.record(db, ctx.audit, "integration.ai_provider_removed", org_id=ctx.org_id, resource_type="ai_provider",
                 resource_id=cid)
    return {"ok": True}


@router.post("/orgs/{org_id}/ai-providers/{cid}/test")
def test_provider(cid: uuid.UUID, ctx: OrgContext = Depends(require("ai.configure")), db: Session = Depends(get_db)):
    c = db.get(AIProviderConfig, cid)
    if not c or c.org_id != ctx.org_id:
        raise HTTPException(404, "provider config not found")
    ok, msg = test_config(c)
    c.last_test_at, c.last_test_ok, c.last_test_message = datetime.now(UTC), ok, msg
    audit.record(db, ctx.audit, "integration.ai_provider_tested", org_id=ctx.org_id, resource_type="ai_provider",
                 resource_id=c.id, result="success" if ok else "failed", failure_reason=None if ok else msg)
    return {"ok": ok, "message": msg}


@router.get("/orgs/{org_id}/ai-usage")
def ai_usage(ctx: OrgContext = Depends(require("ai.configure")), db: Session = Depends(get_db)):
    rows = db.execute(select(AIRun.provider, AIRun.model, AIRun.purpose, func.count(), func.sum(AIRun.input_tokens),
                             func.sum(AIRun.output_tokens), func.sum(AIRun.cost_usd),
                             func.sum(case((AIRun.valid.is_(False), 1), else_=0)))
                      .where(AIRun.org_id == ctx.org_id).group_by(AIRun.provider, AIRun.model, AIRun.purpose)).all()
    return [{"provider": p, "model": m, "purpose": pu, "calls": n, "input_tokens": ti or 0, "output_tokens": to or 0,
             "cost_usd": round(cost or 0, 4), "failed": int(f or 0)} for p, m, pu, n, ti, to, cost, f in rows]
