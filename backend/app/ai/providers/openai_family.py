"""OpenAI and Azure OpenAI (including Azure OpenAI deployments inside Microsoft Foundry).

Uses Chat Completions with a strict JSON schema response format.
For Azure, `model` is the deployment name.
"""
import openai

from app.ai.base import LLMProvider, LLMResult, ProviderError, parse_json_text


class OpenAIProvider(LLMProvider):
    provider = "openai"

    def client(self):
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "OpenAI API key is not configured")
        return openai.OpenAI(api_key=key, organization=self.settings.get("organization") or None,
                             base_url=self.settings.get("base_url") or None, timeout=120.0, max_retries=2)

    def complete_json(self, system, user, schema, *, max_tokens=4000, schema_name="result") -> LLMResult:
        if not self.model:
            raise ProviderError("missing_settings", "model (or Azure deployment name) is required")
        client = self.client()
        try:
            resp = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_schema",
                                 "json_schema": {"name": schema_name, "schema": schema, "strict": True}},
                max_completion_tokens=max_tokens,
            )
        except openai.AuthenticationError as e:
            raise ProviderError("auth_failed", "authentication failed: check the key or Entra ID access") from e
        except openai.NotFoundError as e:
            raise ProviderError("model_not_found", f"model or deployment not found: {self.model}") from e
        except openai.RateLimitError as e:
            raise ProviderError("rate_limited", "rate limited by provider") from e
        except openai.BadRequestError as e:
            raise ProviderError("bad_request", str(e.message)) from e
        except openai.APIStatusError as e:
            raise ProviderError("provider_error", f"provider returned {e.status_code}") from e
        except openai.APIConnectionError as e:
            raise ProviderError("connection_error", "could not reach the provider") from e
        choice = resp.choices[0]
        if getattr(choice.message, "refusal", None):
            raise ProviderError("refused", "the model declined this request")
        if choice.finish_reason == "length":
            raise ProviderError("truncated", "output hit the token limit")
        text = choice.message.content or ""
        usage = resp.usage
        return LLMResult(parse_json_text(text), resp.model, usage.prompt_tokens if usage else 0,
                         usage.completion_tokens if usage else 0, text)


class AzureOpenAIProvider(OpenAIProvider):
    """settings: endpoint (https://<resource>.openai.azure.com), api_version, auth = api_key | entra."""

    provider = "azure_openai"

    def client(self):
        endpoint, version = self.settings.get("endpoint"), self.settings.get("api_version")
        if not endpoint or not version:
            raise ProviderError("missing_settings", "Azure endpoint and api_version are required")
        if self.settings.get("auth") == "entra":
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            provider = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
            return openai.AzureOpenAI(azure_endpoint=endpoint, api_version=version, azure_ad_token_provider=provider,
                                      timeout=120.0)
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "Azure OpenAI key is not configured")
        return openai.AzureOpenAI(azure_endpoint=endpoint, api_version=version, api_key=key, timeout=120.0)
