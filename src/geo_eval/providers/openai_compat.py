"""OpenAI Chat Completions and any OpenAI-compatible API (Venice, OpenRouter, Ollama, vLLM...)."""
from __future__ import annotations

from typing import Any

from geo_eval.providers.base import Completion, Provider, ProviderError, RetryableError, _short, deep_merge, post_json


class OpenAICompatibleProvider(Provider):
    type_name = "openai_compatible"

    @property
    def requires_key(self) -> bool:  # type: ignore[override]
        return bool(self.settings.get("api_key_env"))

    def _request(self, model, messages, temperature, max_tokens, extra_body) -> Completion:
        body: dict[str, Any] = {"model": model, "messages": messages,
                                self.settings.get("max_tokens_param", "max_tokens"): max_tokens}
        if temperature is not None:
            body["temperature"] = temperature
        body = deep_merge(body, self.settings.get("extra_body", {}))
        body = deep_merge(body, extra_body)
        headers = dict(self.settings.get("headers", {}))
        key = self.api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        d = post_json(f"{self.base_url()}/chat/completions", headers, body, self.timeout)
        try:
            choice = d["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            raise RetryableError(f"{self.name}/{model}: unexpected response shape: {_short(str(d), 200)}") from None
        if not text.strip() and choice.get("finish_reason") in ("length", "content_filter"):
            # retrying the same request would fail (and be billed) the same way
            raise ProviderError(f"{self.name}/{model}: empty response (finish_reason={choice['finish_reason']}); "
                                f"for 'length' raise writer_max_tokens / audit_max_tokens")
        u = d.get("usage") or {}
        return Completion(text, dict(u))
