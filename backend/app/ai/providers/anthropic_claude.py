"""Claude via the Anthropic API, and Claude on Microsoft Foundry via AnthropicFoundry.

Uses structured outputs (`output_config.format`) so the reply is schema-valid
JSON. On the first-party API, current models get server-side refusal fallbacks
(`fallbacks="default"`); Foundry does not offer that parameter, so a refusal
there is reported as a provider error and the detection falls back to rules.
"""
import anthropic

from app.ai.base import LLMProvider, LLMResult, ProviderError, parse_json_text

DEFAULT_MODEL = "claude-opus-5-5"
# Models that accept output_config.effort and server-side fallbacks (per Anthropic docs, Nov 2026).
EFFORT_MODELS = ("claude-opus-5", "claude-sonnet-5", "claude-fable-5", "claude-haiku-5", "claude-opus-4-8",
                 "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-4-6")
FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")


def _entra_token_provider(settings: dict):
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    scope = settings.get("entra_scope") or "https://cognitiveservices.azure.com/.default"
    return get_bearer_token_provider(DefaultAzureCredential(), scope)


class AnthropicProvider(LLMProvider):
    provider = "anthropic"

    def client(self):
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "Anthropic API key is not configured")
        return anthropic.Anthropic(api_key=key, timeout=120.0, max_retries=2)

    def _request(self, system: str, user: str, schema: dict, max_tokens: int) -> dict:
        req: dict = {
            "model": self.model or DEFAULT_MODEL,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}},
        }
        if (self.model or DEFAULT_MODEL).startswith(EFFORT_MODELS):
            # Classification and explanation are routine work: low effort keeps cost and latency down.
            req["output_config"]["effort"] = self.settings.get("effort", "low")
        return req

    def _call(self, client, req: dict, use_fallbacks: bool):
        if use_fallbacks and req["model"] in FALLBACK_MODELS:
            return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **req)
        return client.messages.create(**req)

    def complete_json(self, system, user, schema, *, max_tokens=4000, schema_name="result") -> LLMResult:
        client = self.client()
        req = self._request(system, user, schema, max_tokens)
        try:
            msg = self._call(client, req, use_fallbacks=self.provider == "anthropic")
        except anthropic.AuthenticationError as e:
            raise ProviderError("auth_failed", "authentication failed: check the API key") from e
        except anthropic.PermissionDeniedError as e:
            raise ProviderError("permission_denied", str(e.message)) from e
        except anthropic.NotFoundError as e:
            raise ProviderError("model_not_found", f"model or endpoint not found: {req['model']}") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("rate_limited", "rate limited by provider") from e
        except anthropic.BadRequestError as e:
            raise ProviderError("bad_request", str(e.message)) from e
        except anthropic.APIStatusError as e:
            raise ProviderError("provider_error", f"provider returned {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("connection_error", "could not reach the provider") from e
        if msg.stop_reason == "refusal":
            raise ProviderError("refused", "the model declined this request")
        if msg.stop_reason == "max_tokens":
            raise ProviderError("truncated", "output hit max_tokens")
        text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
        return LLMResult(parse_json_text(text), msg.model, msg.usage.input_tokens, msg.usage.output_tokens, text,
                         {"request_id": getattr(msg, "_request_id", None)})


class FoundryClaudeProvider(AnthropicProvider):
    """Claude deployed in Microsoft Foundry. settings: resource (or base_url), auth = api_key | entra."""

    provider = "foundry_claude"

    def client(self):
        resource, base_url = self.settings.get("resource"), self.settings.get("base_url")
        if not resource and not base_url:
            raise ProviderError("missing_settings", "Foundry resource name or base URL is required")
        kwargs = {"resource": resource} if resource else {"base_url": base_url}
        if self.settings.get("auth") == "entra":
            return anthropic.AnthropicFoundry(azure_ad_token_provider=_entra_token_provider(self.settings),
                                              timeout=120.0, **kwargs)
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "Foundry API key is not configured")
        return anthropic.AnthropicFoundry(api_key=key, timeout=120.0, **kwargs)
