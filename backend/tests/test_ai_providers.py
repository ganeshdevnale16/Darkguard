"""AI provider layer: request shapes per provider (SDK clients faked, no network), provenance, guardrails."""
from types import SimpleNamespace

import pytest

from app.ai.base import LLMResult, ProviderError
from app.ai.providers.anthropic_claude import AnthropicProvider, FoundryClaudeProvider
from app.ai.providers.foundry_models import FoundryModelsProvider
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.openai_family import AzureOpenAIProvider, OpenAIProvider
from app.ai.registry import PROVIDERS, build_provider, estimate_cost
from tests.conftest import make_org, register

SCHEMA = {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"],
          "additionalProperties": False}


class Recorder:
    def __init__(self, result):
        self.calls, self.result = [], result

    def __call__(self, **kw):
        self.calls.append(kw)
        return self.result


def claude_msg(text='{"status": "ok"}', stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, model="claude-opus-5-5", content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_registry_has_all_providers():
    assert set(PROVIDERS) == {"openai", "anthropic", "gemini", "azure_openai", "foundry_claude", "foundry_models"}


def test_anthropic_structured_output_effort_and_fallbacks():
    rec = Recorder(claude_msg())
    fake = SimpleNamespace(messages=SimpleNamespace(create=Recorder(None)),
                           beta=SimpleNamespace(messages=SimpleNamespace(create=rec)))
    p = AnthropicProvider("claude-opus-5-5", {}, {"api_key": "sk-test"})
    p.client = lambda: fake
    r = p.complete_json("sys", "user", SCHEMA)
    assert r.data == {"status": "ok"} and r.input_tokens == 10
    call = rec.calls[0]
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert call["output_config"]["effort"] == "low"
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert "thinking" not in call and "temperature" not in call


def test_anthropic_refusal_is_an_error():
    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=Recorder(claude_msg(stop="refusal")))))
    p = AnthropicProvider("claude-opus-5-5", {}, {"api_key": "k"})
    p.client = lambda: fake
    with pytest.raises(ProviderError) as e:
        p.complete_json("s", "u", SCHEMA)
    assert e.value.code == "refused"


def test_foundry_claude_uses_plain_messages_and_requires_resource():
    rec = Recorder(claude_msg())
    fake = SimpleNamespace(messages=SimpleNamespace(create=rec))
    p = FoundryClaudeProvider("claude-opus-5-5", {"resource": "my-foundry"}, {"api_key": "k"})
    p.client = lambda: fake
    assert p.complete_json("s", "u", SCHEMA).data["status"] == "ok"
    assert "fallbacks" not in rec.calls[0]
    with pytest.raises(ProviderError) as e:
        FoundryClaudeProvider("claude-opus-5-5", {}, {"api_key": "k"}).client()
    assert e.value.code == "missing_settings"
    # real client construction with a resource name works offline
    client = FoundryClaudeProvider("claude-opus-5-5", {"resource": "my-foundry"}, {"api_key": "k"}).client()
    assert "my-foundry" in str(client.base_url)


def oai_resp(content='{"status": "ok"}'):
    return SimpleNamespace(model="m", usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3), choices=[
        SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=content, refusal=None))])


@pytest.mark.parametrize("cls,settings", [(OpenAIProvider, {}),
                                          (AzureOpenAIProvider, {"endpoint": "https://x.openai.azure.com",
                                                                 "api_version": "2024-10-21"})])
def test_openai_family_strict_json_schema(cls, settings):
    rec = Recorder(oai_resp())
    p = cls("my-deployment", settings, {"api_key": "k"})
    p.client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=rec)))
    assert p.complete_json("s", "u", SCHEMA, schema_name="ping").data == {"status": "ok"}
    rf = rec.calls[0]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True and rec.calls[0]["model"] == "my-deployment"


def test_azure_requires_endpoint_and_version():
    with pytest.raises(ProviderError):
        AzureOpenAIProvider("dep", {}, {"api_key": "k"}).client()
    c = AzureOpenAIProvider("dep", {"endpoint": "https://x.openai.azure.com", "api_version": "2024-10-21"},
                            {"api_key": "k"}).client()
    assert "x.openai.azure.com" in str(c.base_url)


def test_gemini_json_schema_config():
    rec = Recorder(SimpleNamespace(text='{"status": "ok"}', usage_metadata=SimpleNamespace(prompt_token_count=4,
                                                                                          candidates_token_count=2)))
    p = GeminiProvider("gemini-model", {}, {"api_key": "k"})
    p.client = lambda: SimpleNamespace(models=SimpleNamespace(generate_content=rec))
    assert p.complete_json("s", "u", SCHEMA).output_tokens == 2
    cfg = rec.calls[0]["config"]
    assert cfg.response_mime_type == "application/json" and cfg.response_json_schema == SCHEMA


def test_foundry_models_inference_client():
    rec = Recorder(SimpleNamespace(model="Llama", usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
                                   choices=[SimpleNamespace(message=SimpleNamespace(content='{"status":"ok"}'))]))
    p = FoundryModelsProvider("Llama", {"endpoint": "https://x.services.ai.azure.com/models"}, {"api_key": "k"})
    p.client = lambda: SimpleNamespace(complete=rec)
    assert p.complete_json("s", "u", SCHEMA).data["status"] == "ok"
    assert rec.calls[0]["response_format"] == "json_object" and rec.calls[0]["model"] == "Llama"
    real = FoundryModelsProvider("Llama", {"endpoint": "https://x.services.ai.azure.com/models"}, {"api_key": "k"}).client()
    assert real is not None


def test_cost_estimate_uses_published_claude_rates_only():
    assert estimate_cost("anthropic", "claude-opus-5-5", {}, 1_000_000, 1_000_000) == 24.0
    assert estimate_cost("openai", "some-model", {}, 1_000_000, 0) == 0.0
    assert estimate_cost("openai", "some-model", {"price_in_per_mtok": 2}, 1_000_000, 0) == 2.0


def test_provider_config_api_secrets_write_only_and_test_endpoint(client):
    owner = register(client, "Ai Owner")
    org = make_org(owner, "AI Org")
    r = owner.post(f"/orgs/{org}/ai-providers", {"name": "Claude", "provider": "anthropic",
                                                 "credentials": {"api_key": "sk-ant-secret-value"}})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["model"] == "claude-opus-5-5" and body["is_default"] and "sk-ant" not in str(body)
    assert owner.post(f"/orgs/{org}/ai-providers", {"name": "x", "provider": "openai"}).status_code == 422  # model needed
    assert owner.post(f"/orgs/{org}/ai-providers", {"name": "y", "provider": "nope", "model": "m"}).status_code == 422
    r = owner.post(f"/orgs/{org}/ai-providers", {"name": "Azure", "provider": "azure_openai", "model": "gpt-dep",
                                                 "settings": {"endpoint": "https://x.openai.azure.com",
                                                              "api_version": "2024-10-21", "auth": "entra"}})
    assert r.status_code == 201
    # missing credentials surface as a clear, recorded test failure (no network needed)
    r = owner.post(f"/orgs/{org}/ai-providers", {"name": "Gem", "provider": "gemini", "model": "gemini-model"})
    t = owner.post(f"/orgs/{org}/ai-providers/{r.json()['id']}/test").json()
    assert t["ok"] is False and "missing_credentials" in t["message"]
    audit = owner.get(f"/orgs/{org}/audit-logs?action=integration").json()["items"]
    assert audit and "sk-ant-secret-value" not in str(audit)


def test_ai_explanations_and_guardrails_in_scan(client, demo_shop, monkeypatch):
    """With a provider configured, explanations come from the model; legal-conclusion wording is rejected and
    the template is used instead; every call is recorded with provenance."""
    from tests.test_e2e_scan import CHECKOUT, fill

    calls = []

    def fake(self, system, user, schema, *, max_tokens=4000, schema_name="result"):
        calls.append(schema_name)
        if schema_name.startswith("classify"):
            import re

            ids = re.findall(r'"(s\d+|c\d+)":', user)
            return LLMResult({"items": [{"id": i, "label": "manipulative", "score": 0.95, "rationale": "pressure"}
                                        for i in ids]}, "claude-opus-5-5", 100, 20)
        if "Basket" in user:
            return LLMResult({k: "This violates the law." for k in schema["properties"]}, "claude-opus-5-5", 50, 10)
        return LLMResult({k: f"AI wrote {k}. Potential dark pattern." for k in schema["properties"]},
                         "claude-opus-5-5", 120, 40)

    monkeypatch.setattr(AnthropicProvider, "complete_json", fake)
    demo_shop["state"]["mode"] = "patterns"
    owner = register(client, "Ai Scan")
    org = make_org(owner, "AI Scan Org")
    owner.post(f"/orgs/{org}/ai-providers", {"name": "Claude", "provider": "anthropic", "credentials": {"api_key": "k"}})
    asset = owner.post(f"/orgs/{org}/assets", {"name": "Shop", "asset_type": "ecommerce_website",
                                               "base_url": demo_shop["url"]}).json()
    demo_shop["state"]["token"] = asset["verification"]["token"]
    owner.post(f"/orgs/{org}/assets/{asset['id']}/verification/check", {"method": "well_known_file"})
    r = owner.post(f"/orgs/{org}/scans", {"asset_id": asset["id"], "journeys": [fill(CHECKOUT, demo_shop["url"])]})
    assert owner.get(f"/orgs/{org}/scans/{r.json()['id']}").json()["state"] == "completed"
    items = owner.get(f"/orgs/{org}/findings").json()["items"]
    drip = owner.get(f"/orgs/{org}/findings/{next(i['id'] for i in items if i['category_code'] == 'DRIP_PRICING')}").json()
    assert drip["observation"].startswith("AI wrote") and drip["ai_explanation_run_id"]
    basket = owner.get(f"/orgs/{org}/findings/{next(i['id'] for i in items if i['category_code'] == 'BASKET_SNEAKING')}").json()
    assert "violates" not in basket["observation"].lower()  # rejected -> template text
    usage = owner.get(f"/orgs/{org}/ai-usage").json()
    assert sum(u["calls"] for u in usage) >= 3 and any(u["failed"] for u in usage)
    assert any(c.startswith("classify_") for c in calls)


def test_build_provider_unknown():
    with pytest.raises(ProviderError):
        build_provider("nope", "m", {}, None)
