"""Provider-neutral interface for LLM calls.

DarkGuard only asks models for JSON that matches a schema (classification
signals, explanation text). Every provider adapter implements `complete_json`.
"""
from dataclasses import dataclass, field


class ProviderError(Exception):
    """A provider call failed or returned unusable output. `code` is stable for UI/tests."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class LLMResult:
    data: dict
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    raw_text: str = ""
    meta: dict = field(default_factory=dict)


class LLMProvider:
    provider: str = "base"

    def __init__(self, model: str, settings: dict, credentials: dict):
        self.model, self.settings, self.credentials = model, settings, credentials

    def complete_json(self, system: str, user: str, schema: dict, *, max_tokens: int = 4000,
                      schema_name: str = "result") -> LLMResult:
        raise NotImplementedError


def parse_json_text(text: str) -> dict:
    import json

    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProviderError("invalid_json", f"model output was not valid JSON: {e}") from e
    if not isinstance(data, dict):
        raise ProviderError("invalid_json", "model output was not a JSON object")
    return data
