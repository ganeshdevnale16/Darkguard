"""Builds a provider adapter from a stored AIProviderConfig."""
from app.ai.base import LLMProvider, ProviderError
from app.ai.providers.anthropic_claude import AnthropicProvider, FoundryClaudeProvider
from app.ai.providers.foundry_models import FoundryModelsProvider
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.openai_family import AzureOpenAIProvider, OpenAIProvider
from app.core.crypto import decrypt_json

PROVIDERS: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "azure_openai": AzureOpenAIProvider,
    "foundry_claude": FoundryClaudeProvider,
    "foundry_models": FoundryModelsProvider,
}

# What each provider needs; drives validation and the settings form in the UI.
PROVIDER_SPECS = {
    "openai": {"label": "OpenAI", "settings": ["organization", "base_url"], "secrets": ["api_key"],
               "model_hint": "an OpenAI model name available to your account"},
    "anthropic": {"label": "Anthropic Claude", "settings": ["effort"], "secrets": ["api_key"],
                  "default_model": "claude-opus-5-5"},
    "gemini": {"label": "Google Gemini", "settings": ["vertexai", "project", "location"], "secrets": ["api_key"],
               "model_hint": "a Gemini model name"},
    "azure_openai": {"label": "Azure OpenAI", "settings": ["endpoint", "api_version", "auth"], "secrets": ["api_key"],
                     "model_hint": "your deployment name"},
    "foundry_claude": {"label": "Claude in Microsoft Foundry", "settings": ["resource", "base_url", "auth", "entra_scope", "effort"],
                       "secrets": ["api_key"], "default_model": "claude-opus-5-5"},
    "foundry_models": {"label": "Microsoft Foundry models (Model Inference API)", "settings": ["endpoint", "auth"],
                       "secrets": ["api_key"], "model_hint": "the deployed model name"},
}

# USD per million tokens. Claude first-party rates (also billed on Foundry) from Anthropic's published table;
# other providers' prices are not hardcoded: set settings.price_in_per_mtok / price_out_per_mtok per config.
CLAUDE_PRICES = {
    "claude-fable-5-2": (8.0, 40.0), "claude-opus-5-5": (4.0, 20.0), "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0), "claude-sonnet-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-4-8": (5.0, 25.0), "claude-sonnet-4-6": (3.0, 15.0), "claude-haiku-4-5": (1.0, 5.0),
}


def build_provider(provider: str, model: str, settings: dict, credentials_enc: str | None) -> LLMProvider:
    cls = PROVIDERS.get(provider)
    if not cls:
        raise ProviderError("unknown_provider", f"unknown provider {provider}")
    return cls(model, settings or {}, decrypt_json(credentials_enc))


def estimate_cost(provider: str, model: str, settings: dict, tin: int, tout: int) -> float:
    if settings.get("price_in_per_mtok") is not None:
        pin, pout = float(settings["price_in_per_mtok"]), float(settings.get("price_out_per_mtok", 0))
    elif provider in ("anthropic", "foundry_claude") and model in CLAUDE_PRICES:
        pin, pout = CLAUDE_PRICES[model]
    else:
        return 0.0
    return round(tin / 1e6 * pin + tout / 1e6 * pout, 6)
