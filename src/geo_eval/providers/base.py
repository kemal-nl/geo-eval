"""Provider base class: HTTP, retries with backoff, rate limiting, errors."""
from __future__ import annotations

import http.client
import json
import logging
import math
import random
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from geo_eval.keys import get_key, redact

log = logging.getLogger("geo_eval.providers")

RETRYABLE_STATUS = {408, 409, 425, 429}  # plus every 5xx


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: urllib would forward auth headers to the new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _short(text: str, n: int = 300) -> str:
    """Redact first, then truncate, so a key can never be partially exposed."""
    return redact(text)[:n]


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        v = float(value)
        return max(0.0, v) if math.isfinite(v) else None
    except ValueError:
        pass
    try:
        import datetime as dt
        import email.utils
        when = email.utils.parsedate_to_datetime(value)
        return max(0.0, (when - dt.datetime.now(dt.timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        return None


class ProviderError(RuntimeError):
    """A request failed and should not be retried (bad key, bad model, bad request)."""


class RetryableError(ProviderError):
    def __init__(self, msg: str, retry_after: float | None = None):
        super().__init__(msg)
        self.retry_after = retry_after


@dataclass
class Completion:
    text: str
    usage: dict[str, Any] = field(default_factory=dict)  # prompt_tokens, completion_tokens, total_tokens
    latency_s: float | None = None


class RateLimiter:
    """Thread-safe limiter that spaces requests to at most ``rpm`` per minute."""

    def __init__(self, rpm: float | None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.interval = 60.0 / rpm if rpm else 0.0
        self._next = 0.0
        self._lock = threading.Lock()
        self._clock, self._sleep = clock, sleep

    def acquire(self) -> None:
        if not self.interval:
            return
        with self._lock:
            now = self._clock()
            wait = self._next - now
            self._next = max(now, self._next) + self.interval
        if wait > 0:
            self._sleep(wait)


def post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> dict[str, Any]:
    """POST JSON and return the decoded response, mapping failures to provider errors."""
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = _short(e.read().decode("utf-8", "replace"))
        msg = f"HTTP {e.code} from {url.split('?')[0]}: {detail}"
        if 300 <= e.code < 400:
            raise ProviderError(f"HTTP {e.code} redirect from {url.split('?')[0]} refused (credentials are never "
                                f"sent to another URL); set base_url to the final endpoint") from None
        if e.code in RETRYABLE_STATUS or e.code >= 500:
            raise RetryableError(msg, parse_retry_after(e.headers.get("Retry-After") if e.headers else None)) from None
        raise ProviderError(msg) from None
    except (OSError, http.client.HTTPException) as e:  # URLError, timeouts, resets, TLS errors, IncompleteRead
        raise RetryableError(f"network error calling {url.split('?')[0]}: {_short(str(e))}") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RetryableError(f"invalid JSON from {url.split('?')[0]}: {e}") from None


class Provider:
    """Base class. Subclasses implement ``_request`` (one attempt, no retries)."""

    type_name = "base"
    requires_key = True

    def __init__(self, name: str, settings: dict[str, Any]):
        self.name = name
        self.settings = settings
        self.timeout = float(settings.get("timeout", 300))
        self.max_retries = int(settings.get("max_retries", 5))
        self.backoff_base = float(settings.get("backoff_base", 5.0))
        self.backoff_max = float(settings.get("backoff_max", 120.0))
        self.limiter = RateLimiter(settings.get("requests_per_minute"))
        self._sleep = time.sleep

    # -- helpers -----------------------------------------------------------
    def api_key(self) -> str | None:
        env = self.settings.get("api_key_env")
        key = get_key(env)
        if self.requires_key and env and not key:
            raise ProviderError(f"provider {self.name!r}: environment variable {env} is not set "
                                f"(add it to your shell or a .env file)")
        return key

    def base_url(self) -> str:
        import os
        env = self.settings.get("base_url_env")
        url = (os.environ.get(env, "").strip() if env else "") or self.settings.get("base_url", "")
        if not url:
            raise ProviderError(f"provider {self.name!r}: no base_url configured")
        return url.rstrip("/")

    # -- public API --------------------------------------------------------
    def complete(self, model: str, messages: list[dict[str, str]], temperature: float | None,
                 max_tokens: int, extra_body: dict[str, Any] | None = None) -> Completion:
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.acquire()
            t0 = time.monotonic()
            try:
                c = self._request(model, messages, temperature, max_tokens, extra_body or {})
                if not c.text.strip():
                    raise RetryableError(f"{self.name}/{model}: empty response content")
                c.latency_s = round(time.monotonic() - t0, 3)
                return c
            except RetryableError as e:
                last = e
                if attempt == self.max_retries:
                    break
                # Retry-After is honoured, but never beyond backoff_max: a server asking for an hour
                # (or sending garbage) must not stall every worker thread.
                delay = min(self.backoff_max, e.retry_after if e.retry_after is not None
                            else self.backoff_base * 2 ** attempt)
                delay += random.uniform(0, delay * 0.1)
                log.warning("%s/%s: %s (retry %d/%d in %.1fs)", self.name, model, redact(str(e)), attempt + 1,
                            self.max_retries, delay)
                self._sleep(delay)
        raise ProviderError(redact(f"{self.name}/{model}: failed after {self.max_retries + 1} attempts: {last}"))

    def _request(self, model: str, messages: list[dict[str, str]], temperature: float | None,
                 max_tokens: int, extra_body: dict[str, Any]) -> Completion:  # pragma: no cover
        raise NotImplementedError


def deep_merge(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    for k, v in b.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out
