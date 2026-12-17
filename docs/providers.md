# Providers

geo-eval talks to model APIs over plain HTTPS with the Python standard library. It uses no vendor SDKs.

| Type | Endpoint | Used by presets |
|---|---|---|
| `openai_compatible` | `POST {base_url}/chat/completions` | `openai`, `venice`, `openrouter`, `ollama` |
| `anthropic` | `POST {base_url}/messages` (header `anthropic-version: 2023-06-01`) | `anthropic` |
| `gemini` | `POST {base_url}/models/{model}:generateContent` | `gemini` |
| `mock` | none (offline, deterministic) | `mock` |

Run `geo-eval providers` to see the presets and whether each key variable is set. The command never prints key values.

## Notes per API

- **OpenAI.** The preset sends `max_completion_tokens`. Some reasoning models reject a non-default `temperature`. For those, set `supports_temperature = false` on the model.
- **Anthropic.** System messages are moved to the top-level `system` field. Usage `input_tokens`/`output_tokens` are normalised to `prompt_tokens`/`completion_tokens`.
- **Gemini.** `assistant` turns are sent as `model`. "Thought" parts are dropped from the returned text. `maxOutputTokens` may include thinking tokens on thinking models, so leave headroom.
- **Venice.** The preset disables Venice's own system prompt (`venice_parameters.include_venice_system_prompt = false`), as the reference study did. `VENICE_BASE_URL` overrides the base URL.
- **Ollama / vLLM / LM Studio / other OpenAI-compatible endpoints.** Define a `[providers.<name>]` table with `type = "openai_compatible"` and a `base_url`. Omit `api_key_env` if the endpoint has no auth.

## Reliability

- **Retries.** HTTP 408/409/425/429 and all 5xx responses, network errors, timeouts, invalid JSON and empty responses are retried up to `max_retries` times. Waits follow exponential backoff (`backoff_base × 2^attempt`, capped at `backoff_max`, plus 0–10% jitter). A `Retry-After` header (seconds or HTTP date) is honoured when present, up to `backoff_max`, so one server asking for an hour cannot stall every worker. Connections dropped while reading the response are retried too.
- **Truncated or blocked output is not retried.** An empty reply whose finish reason is the token limit, a content filter or a blocked prompt (OpenAI `finish_reason` `length`/`content_filter`, Anthropic `stop_reason` `max_tokens`/`refusal`, Gemini `finishReason` such as `MAX_TOKENS`/`SAFETY` or a `blockReason`) fails at once, because the same request would fail, and be billed, the same way. Reasoning models that spend the budget on thinking show up here: raise `writer_max_tokens` / `audit_max_tokens`.
- **Fail fast.** Other HTTP errors, such as 400, 401, 403 and 404, are not retried. The error message includes the first 300 characters of the response body, with keys redacted.
- **No redirects.** Redirects are refused, because following them would send the API key to another URL. Point `base_url` at the final endpoint.
- **Latency** is the wall-clock time of the successful attempt. It excludes failed attempts and backoff waits.
- **Rate limiting.** `requests_per_minute` spaces requests across all worker threads that share a provider.
- **Resumability.** Every call writes its own result file, atomically through a temp file and rename. Rerunning `geo-eval run` skips files that already exist. If existing texts were written with different prompts, sources or model ids than the config now says, `run` refuses (unless `--force`) instead of silently mixing results. `score` only counts records that belong to the current config.
- **Budget guard.** `geo-eval run --dry-run` shows the call count. `--max-calls N` refuses to start a run that would exceed N calls.

## Verification status

All provider types are covered by tests against a local fake HTTP server. The tests check request format, headers, retries, `Retry-After`, fail-fast errors and key redaction. The reference study ran against Venice. The OpenAI, Anthropic and Gemini adapters follow the public API documentation but had not been used in a published study at release time. If you hit a problem, please open an issue and include the redacted error message.

## Adding a provider type

1. Subclass `geo_eval.providers.base.Provider` and implement `_request(model, messages, temperature, max_tokens, extra_body) -> Completion` for a single attempt. Raise `RetryableError` for transient failures and `ProviderError` for permanent ones. `post_json` already maps HTTP errors this way.
2. Register the class in `TYPES`, and optionally add a preset to `PRESETS`, in `geo_eval/providers/__init__.py`.
3. Add tests to `tests/test_providers.py` that use the `FakeAPI` server.
