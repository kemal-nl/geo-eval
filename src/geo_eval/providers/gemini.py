"""Google Gemini generateContent API (native, no SDK)."""
from __future__ import annotations

import urllib.parse
from typing import Any

from geo_eval.providers.anthropic import split_system
from geo_eval.providers.base import Completion, Provider, ProviderError, RetryableError, _short, deep_merge, post_json


class GeminiProvider(Provider):
    type_name = "gemini"

    def _request(self, model, messages, temperature, max_tokens, extra_body) -> Completion:
        system, rest = split_system(messages)
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in rest]
        gen: dict[str, Any] = {"maxOutputTokens": max_tokens}
        if temperature is not None:
            gen["temperature"] = temperature
        body: dict[str, Any] = {"contents": contents, "generationConfig": gen}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        body = deep_merge(deep_merge(body, self.settings.get("extra_body", {})), extra_body)
        headers = {"x-goog-api-key": self.api_key() or "", **self.settings.get("headers", {})}
        url = f"{self.base_url()}/models/{urllib.parse.quote(model, safe='')}:generateContent"
        d = post_json(url, headers, body, self.timeout)
        block = (d.get("promptFeedback") or {}).get("blockReason") if isinstance(d, dict) else None
        if block and not d.get("candidates"):
            raise ProviderError(f"{self.name}/{model}: prompt blocked (blockReason={block})")
        try:
            cand = d["candidates"][0]
            parts = (cand.get("content") or {}).get("parts", [])
        except (KeyError, IndexError, TypeError, AttributeError):
            raise RetryableError(f"{self.name}/{model}: no candidates in response: {_short(str(d), 200)}") from None
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        reason = cand.get("finishReason")
        if not text.strip() and reason and reason not in ("STOP", "FINISH_REASON_UNSPECIFIED", "OTHER"):
            # MAX_TOKENS (often thinking used the whole budget), SAFETY, RECITATION...: a retry fails the same way
            raise ProviderError(f"{self.name}/{model}: empty response (finishReason={reason}); "
                                f"for MAX_TOKENS raise writer_max_tokens / audit_max_tokens")
        u = d.get("usageMetadata") or {}
        usage = {"prompt_tokens": u.get("promptTokenCount"), "completion_tokens": u.get("candidatesTokenCount"),
                 "total_tokens": u.get("totalTokenCount")}
        return Completion(text, {k: v for k, v in usage.items() if v is not None})
