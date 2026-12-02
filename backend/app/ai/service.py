"""Runs schema-bound LLM calls for an organisation and records provenance.

Rules decide detections; the LLM only (a) scores text snippets as extra
signals and (b) writes explanation prose from facts it is given. If no
provider is configured, or a call fails, callers fall back to rules and
templates. Nothing an LLM returns can change scan configuration.
"""
import time
import uuid

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import ProviderError
from app.ai.registry import build_provider, estimate_cost
from app.core.security import sha256_hex
from app.models import AIProviderConfig, AIRun


def pick_config(db: Session, org_id, purpose: str) -> AIProviderConfig | None:
    rows = db.scalars(select(AIProviderConfig).where(AIProviderConfig.org_id == org_id,
                                                     AIProviderConfig.enabled.is_(True))
                      .order_by(AIProviderConfig.is_default.desc(), AIProviderConfig.created_at)).all()
    for cfg in rows:
        if not cfg.purposes or purpose in cfg.purposes:
            return cfg
    return None


def run_json(db: Session, org_id, *, purpose: str, prompt_id: str, prompt_version: str, system: str, user: str,
             schema: dict, scan_id=None, validator=None, config: AIProviderConfig | None = None,
             max_tokens: int = 4000) -> tuple[dict | None, uuid.UUID | None]:
    cfg = config or pick_config(db, org_id, purpose)
    if not cfg:
        return None, None
    input_hash = sha256_hex("\x1f".join([cfg.provider, cfg.model, prompt_id, prompt_version, system, user]))
    cached = db.scalar(select(AIRun).where(AIRun.org_id == org_id, AIRun.input_hash == input_hash,
                                           AIRun.valid.is_(True)).limit(1))
    if cached:
        return cached.output, cached.id
    run = AIRun(org_id=org_id, provider=cfg.provider, model=cfg.model, purpose=purpose, prompt_id=prompt_id,
                prompt_version=prompt_version, input_hash=input_hash, scan_id=scan_id)
    t0 = time.monotonic()
    try:
        provider = build_provider(cfg.provider, cfg.model, cfg.settings, cfg.credentials_enc)
        result = provider.complete_json(system, user, schema, max_tokens=max_tokens, schema_name=prompt_id)
        run.model = result.model or cfg.model
        run.input_tokens, run.output_tokens = result.input_tokens, result.output_tokens
        run.cost_usd = estimate_cost(cfg.provider, cfg.model, cfg.settings, result.input_tokens, result.output_tokens)
        jsonschema.validate(result.data, schema)
        if validator:
            validator(result.data)
        run.output, run.valid = result.data, True
    except (ProviderError, jsonschema.ValidationError, ValueError) as e:
        run.valid, run.error = False, f"{getattr(e, 'code', type(e).__name__)}: {str(e)[:500]}"
    except Exception as e:  # never let an AI failure break a scan
        run.valid, run.error = False, f"unexpected: {type(e).__name__}: {str(e)[:300]}"
    run.latency_ms = int((time.monotonic() - t0) * 1000)
    db.add(run)
    db.flush()
    return (run.output if run.valid else None), run.id


def test_config(cfg: AIProviderConfig) -> tuple[bool, str]:
    schema = {"type": "object", "properties": {"status": {"type": "string", "enum": ["ok"]}},
              "required": ["status"], "additionalProperties": False}
    try:
        provider = build_provider(cfg.provider, cfg.model, cfg.settings, cfg.credentials_enc)
        r = provider.complete_json("You are a connectivity check. Reply with the requested JSON only.",
                                   'Return {"status": "ok"}.', schema, max_tokens=2000, schema_name="ping")
        jsonschema.validate(r.data, schema)
        return True, f"ok ({r.model}, {r.input_tokens}+{r.output_tokens} tokens)"
    except ProviderError as e:
        return False, f"{e.code}: {e}"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:300]}"
