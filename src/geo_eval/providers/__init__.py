"""Provider registry and built-in presets.

A *provider* is an API endpoint (type + base URL + key variable). A *model* in a
study config points at a provider by name. Built-in presets can be used as-is
or overridden/extended in the study's ``[providers.<name>]`` table.
"""
from __future__ import annotations

from typing import Any

from geo_eval.providers.anthropic import AnthropicProvider
from geo_eval.providers.base import Completion, Provider, ProviderError, RetryableError, deep_merge
from geo_eval.providers.gemini import GeminiProvider
from geo_eval.providers.mock import MockProvider
from geo_eval.providers.openai_compat import OpenAICompatibleProvider

TYPES: dict[str, type[Provider]] = {
    "openai_compatible": OpenAICompatibleProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "mock": MockProvider,
}

PRESETS: dict[str, dict[str, Any]] = {
    "openai": {"type": "openai_compatible", "base_url": "https://api.openai.com/v1",
               "api_key_env": "OPENAI_API_KEY", "max_tokens_param": "max_completion_tokens"},
    "anthropic": {"type": "anthropic", "base_url": "https://api.anthropic.com/v1",
                  "api_key_env": "ANTHROPIC_API_KEY"},
    "gemini": {"type": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta",
               "api_key_env": "GEMINI_API_KEY"},
    "venice": {"type": "openai_compatible", "base_url": "https://api.venice.ai/api/v1",
               "base_url_env": "VENICE_BASE_URL", "api_key_env": "VENICE_API_KEY",
               "extra_body": {"venice_parameters": {"include_venice_system_prompt": False}}},
    "openrouter": {"type": "openai_compatible", "base_url": "https://openrouter.ai/api/v1",
                   "api_key_env": "OPENROUTER_API_KEY"},
    "ollama": {"type": "openai_compatible", "base_url": "http://localhost:11434/v1", "api_key_env": None},
    "mock": {"type": "mock"},
}


def resolve_settings(name: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    base = PRESETS.get(name, {})
    settings = deep_merge(base, overrides or {})
    if "type" not in settings:
        raise ProviderError(f"provider {name!r} is not a built-in preset; set its 'type' "
                            f"(one of {sorted(TYPES)}) in [providers.{name}]")
    if settings["type"] not in TYPES:
        raise ProviderError(f"provider {name!r}: unknown type {settings['type']!r} (one of {sorted(TYPES)})")
    return settings


def build(name: str, overrides: dict[str, Any] | None = None) -> Provider:
    settings = resolve_settings(name, overrides)
    return TYPES[settings["type"]](name, settings)


__all__ = ["Completion", "Provider", "ProviderError", "RetryableError", "PRESETS", "TYPES", "build",
           "resolve_settings"]
