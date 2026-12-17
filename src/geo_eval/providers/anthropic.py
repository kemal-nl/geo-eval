"""Anthropic Messages API (native, no SDK)."""
from __future__ import annotations

from typing import Any

from geo_eval.providers.base import Completion, Provider, ProviderError, RetryableError, _short, deep_merge, post_json


def split_system(messages: list[dict[str, str]]) -> tuple[str, list[dict[str, str]]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    rest = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    return system, rest


class AnthropicProvider(Provider):
    type_name = "anthropic"

    def _request(self, model, messages, temperature, max_tokens, extra_body) -> Completion:
        system, rest = split_system(messages)
        body: dict[str, Any] = {"model": model, "messages": rest, "max_tokens": max_tokens}
        if system:
            body["system"] = system
        if temperature is not None:
            body["temperature"] = temperature
        body = deep_merge(deep_merge(body, self.settings.get("extra_body", {})), extra_body)
        headers = {"x-api-key": self.api_key() or "",
                   "anthropic-version": self.settings.get("api_version", "2023-06-01"),
                   **self.settings.get("headers", {})}
        d = post_json(f"{self.base_url()}/messages", headers, body, self.timeout)
        if not isinstance(d.get("content"), list):
            raise RetryableError(f"{self.name}/{model}: unexpected response shape: {_short(str(d), 200)}")
        text = "".join(b.get("text", "") for b in d["content"] if b.get("type") == "text")
        if not text.strip() and d.get("stop_reason") in ("max_tokens", "refusal"):
            raise ProviderError(f"{self.name}/{model}: empty response (stop_reason={d['stop_reason']}); "
                                f"for max_tokens raise writer_max_tokens / audit_max_tokens")
        u = d.get("usage") or {}
        usage = {"prompt_tokens": u.get("input_tokens"), "completion_tokens": u.get("output_tokens")}
        if None not in usage.values():
            usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return Completion(text, usage)
