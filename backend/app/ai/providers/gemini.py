"""Google Gemini via the google-genai SDK (Gemini API key, or Vertex AI with project/location)."""
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.ai.base import LLMProvider, LLMResult, ProviderError, parse_json_text


class GeminiProvider(LLMProvider):
    provider = "gemini"

    def client(self):
        if self.settings.get("vertexai"):
            if not self.settings.get("project") or not self.settings.get("location"):
                raise ProviderError("missing_settings", "Vertex AI needs project and location")
            return genai.Client(vertexai=True, project=self.settings["project"], location=self.settings["location"])
        key = self.credentials.get("api_key")
        if not key:
            raise ProviderError("missing_credentials", "Gemini API key is not configured")
        return genai.Client(api_key=key)

    def complete_json(self, system, user, schema, *, max_tokens=4000, schema_name="result") -> LLMResult:
        if not self.model:
            raise ProviderError("missing_settings", "Gemini model name is required")
        client = self.client()
        try:
            resp = client.models.generate_content(
                model=self.model,
                contents=user,
                config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                                   response_json_schema=schema, max_output_tokens=max_tokens),
            )
        except genai_errors.ClientError as e:
            code = getattr(e, "code", 400)
            mapped = {401: "auth_failed", 403: "permission_denied", 404: "model_not_found", 429: "rate_limited"}
            raise ProviderError(mapped.get(code, "bad_request"), str(e)) from e
        except genai_errors.ServerError as e:
            raise ProviderError("provider_error", str(e)) from e
        text = resp.text or ""
        if not text:
            raise ProviderError("refused", "the model returned no content (possibly blocked)")
        um = resp.usage_metadata
        return LLMResult(parse_json_text(text), self.model, (um.prompt_token_count or 0) if um else 0,
                         (um.candidates_token_count or 0) if um else 0, text)
