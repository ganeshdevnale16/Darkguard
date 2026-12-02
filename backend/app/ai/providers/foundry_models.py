"""Other models deployed in Microsoft Foundry (e.g. Llama, Mistral, DeepSeek, Phi) through the
Azure AI Model Inference API (azure-ai-inference SDK).

settings: endpoint (the Foundry project's inference endpoint), auth = api_key | entra.
`model` is the deployment/model name sent with each request.
"""
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
)

from app.ai.base import LLMProvider, LLMResult, ProviderError, parse_json_text


class FoundryModelsProvider(LLMProvider):
    provider = "foundry_models"

    def client(self):
        from azure.ai.inference import ChatCompletionsClient

        endpoint = self.settings.get("endpoint")
        if not endpoint:
            raise ProviderError("missing_settings", "Foundry inference endpoint is required")
        if self.settings.get("auth") == "entra":
            from azure.identity import DefaultAzureCredential

            return ChatCompletionsClient(endpoint=endpoint, credential=DefaultAzureCredential(),
                                         credential_scopes=["https://cognitiveservices.azure.com/.default"])
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "Foundry API key is not configured")
        return ChatCompletionsClient(endpoint=endpoint, credential=AzureKeyCredential(key))

    def complete_json(self, system, user, schema, *, max_tokens=4000, schema_name="result") -> LLMResult:
        import json

        from azure.ai.inference.models import SystemMessage, UserMessage

        client = self.client()
        # Not every Foundry model supports JSON-schema output, so the schema is also stated in the prompt
        # and the reply is validated afterwards.
        system_full = system + "\n\nReply with only a JSON object matching this JSON Schema:\n" + json.dumps(schema)
        try:
            resp = client.complete(messages=[SystemMessage(content=system_full), UserMessage(content=user)],
                                   model=self.model or None, response_format="json_object", max_tokens=max_tokens)
        except ClientAuthenticationError as e:
            raise ProviderError("auth_failed", "authentication failed") from e
        except HttpResponseError as e:
            code = {401: "auth_failed", 403: "permission_denied", 404: "model_not_found", 429: "rate_limited"}
            raise ProviderError(code.get(e.status_code, "provider_error"), str(e.message)) from e
        except ServiceRequestError as e:
            raise ProviderError("connection_error", "could not reach the Foundry endpoint") from e
        text = resp.choices[0].message.content or ""
        usage = resp.usage
        return LLMResult(parse_json_text(text), resp.model or self.model, usage.prompt_tokens if usage else 0,
                         usage.completion_tokens if usage else 0, text)
