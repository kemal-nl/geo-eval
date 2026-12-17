"""Provider tests against a local fake HTTP server: no real API calls, no keys needed."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from geo_eval.keys import redact
from geo_eval.providers import PRESETS, ProviderError, build
from geo_eval.providers.base import RateLimiter

MSGS = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "draft"}, {"role": "user", "content": "check it"}]


class FakeAPI:
    """Serves queued (status, body, headers) responses and records requests."""

    def __init__(self):
        self.queue, self.requests = [], []
        api = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                api.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                status, payload, headers = api.queue.pop(0)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, status, payload, headers=None):
        self.queue.append((status, payload, headers or {}))


@pytest.fixture
def api():
    a = FakeAPI()
    yield a
    a.server.shutdown()


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "TEST_KEY"):
        monkeypatch.setenv(k, "sk-test-123456789")


def make(name, url, **kw):
    p = build(name, {"base_url": url, "backoff_base": 0.0, **kw})
    p._sleep = lambda s: None
    return p


def test_openai_request_and_usage(api):
    api.reply(200, {"choices": [{"message": {"content": "hello"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}})
    c = make("openai", api.url).complete("m", MSGS, 0.0, 100)
    assert c.text == "hello" and c.usage["prompt_tokens"] == 5 and c.latency_s is not None
    r = api.requests[0]
    assert r["path"] == "/chat/completions"
    assert r["headers"]["Authorization"] == "Bearer sk-test-123456789"
    assert r["body"]["max_completion_tokens"] == 100 and r["body"]["messages"] == MSGS


def test_venice_preset_disables_venice_system_prompt(api, monkeypatch):
    monkeypatch.setenv("VENICE_API_KEY", "k-venice-123456")
    monkeypatch.delenv("VENICE_BASE_URL", raising=False)
    api.reply(200, {"choices": [{"message": {"content": "ok"}}]})
    make("venice", api.url).complete("m", MSGS, 0.7, 10)
    b = api.requests[0]["body"]
    assert b["venice_parameters"] == {"include_venice_system_prompt": False}
    assert b["max_tokens"] == 10 and b["temperature"] == 0.7


def test_temperature_omitted_when_none(api):
    api.reply(200, {"choices": [{"message": {"content": "ok"}}]})
    make("openai", api.url).complete("m", MSGS, None, 10)
    assert "temperature" not in api.requests[0]["body"]


def test_anthropic_format(api):
    api.reply(200, {"content": [{"type": "text", "text": "hi "}, {"type": "text", "text": "there"}],
                    "usage": {"input_tokens": 7, "output_tokens": 2}})
    c = make("anthropic", api.url).complete("claude-x", MSGS, 0.0, 50)
    assert c.text == "hi there" and c.usage == {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}
    r = api.requests[0]
    assert r["path"] == "/messages" and r["headers"]["X-Api-Key"] == "sk-test-123456789"
    assert r["body"]["system"] == "sys" and [m["role"] for m in r["body"]["messages"]] == ["user", "assistant", "user"]


def test_gemini_format(api):
    api.reply(200, {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "ok"}]}}],
                    "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 1, "totalTokenCount": 4}})
    c = make("gemini", api.url).complete("gemini-x", MSGS, 0.0, 50)
    assert c.text == "ok" and c.usage["prompt_tokens"] == 3
    r = api.requests[0]
    assert r["path"] == "/models/gemini-x:generateContent"
    assert [x["role"] for x in r["body"]["contents"]] == ["user", "model", "user"]
    assert r["body"]["systemInstruction"]["parts"][0]["text"] == "sys"


def test_retries_on_429_then_succeeds(api):
    slept = []
    api.reply(429, {"error": "slow down"}, {"Retry-After": "2"})
    api.reply(503, {"error": "busy"})
    api.reply(200, {"choices": [{"message": {"content": "ok"}}]})
    p = make("openai", api.url)
    p._sleep = slept.append
    assert p.complete("m", MSGS, 0, 10).text == "ok"
    assert len(api.requests) == 3 and slept[0] >= 2


def test_retries_on_empty_content_then_gives_up(api):
    for _ in range(3):
        api.reply(200, {"choices": [{"message": {"content": ""}}]})
    with pytest.raises(ProviderError, match="failed after 3 attempts"):
        make("openai", api.url, max_retries=2).complete("m", MSGS, 0, 10)


def test_auth_error_is_not_retried_and_key_is_redacted(api):
    api.reply(401, {"error": "bad key sk-test-123456789"})
    with pytest.raises(ProviderError) as e:
        make("openai", api.url).complete("m", MSGS, 0, 10)
    assert len(api.requests) == 1
    assert "sk-test-123456789" not in str(e.value) and "***" in str(e.value)


def test_missing_key_gives_clear_error(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ProviderError, match="OPENAI_API_KEY is not set"):
        build("openai").complete("m", MSGS, 0, 10)


def test_custom_openai_compatible_without_key(api):
    api.reply(200, {"choices": [{"message": {"content": "ok"}}]})
    p = make("local", api.url, type="openai_compatible", api_key_env=None)
    assert p.complete("m", MSGS, 0, 10).text == "ok"
    assert "Authorization" not in api.requests[0]["headers"]


def test_unknown_provider_needs_type():
    with pytest.raises(ProviderError, match="not a built-in preset"):
        build("nope")


def test_rate_limiter_spaces_calls():
    t = [0.0]
    slept = []
    lim = RateLimiter(60, clock=lambda: t[0], sleep=slept.append)
    lim.acquire()
    lim.acquire()
    lim.acquire()
    assert slept == [1.0, 2.0]


def test_redact_only_known_keys():
    assert redact("nothing secret") == "nothing secret"


def test_presets_never_contain_keys():
    for s in PRESETS.values():
        assert not any(k.lower() in ("api_key", "key", "token") for k in s)


def test_mock_provider_is_deterministic():
    p = build("mock")
    w = p.complete("mock-a", [{"role": "user", "content": "Write.\n<source>\n# Title\n**$5**\n</source>"}], 0.7, 10)
    assert w.text == "Title\n$5"
    fmt = 'Respond only with JSON:\n{"issues": [{"quote": "q", "problem": "p"}], "verdict": "publish" or "revise"}'
    a = p.complete("mock-a", [{"role": "user", "content": "<source>\nx\n</source>\n<text>\nPrice $5\n</text>\n" + fmt}],
                   0, 10)
    assert json.loads(a.text) == {"issues": [{"quote": "Price $5", "problem": "mock: flagged for review"}],
                                  "verdict": "revise"}
    lenient = p.complete("m-lenient", [{"role": "user", "content": "<s>\nx\n</s>\n<t>\n$5\n</t>\n" + fmt}], 0, 10)
    assert json.loads(lenient.text)["issues"] == []


def test_redirects_are_refused_so_keys_never_leave(api):
    api.reply(307, {}, {"Location": "http://example.invalid/steal"})
    with pytest.raises(ProviderError, match="redirect"):
        make("openai", api.url).complete("m", MSGS, 0, 10)
    assert len(api.requests) == 1


def test_retry_after_http_date():
    from geo_eval.providers.base import parse_retry_after
    assert parse_retry_after("3") == 3.0
    assert parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0  # in the past -> no wait
    assert parse_retry_after("garbage") is None


def test_unexpected_response_is_redacted_before_truncation(api):
    for _ in range(2):
        api.reply(200, {"weird": "x" * 190 + "sk-test-123456789"})
    with pytest.raises(ProviderError) as e:
        make("openai", api.url, max_retries=1).complete("m", MSGS, 0, 10)
    assert "sk-test" not in str(e.value)


# ---- hardening (v1.0.0 review) --------------------------------------------------------

def test_retry_after_is_capped_by_backoff_max(api):
    slept = []
    api.reply(429, {"error": "come back tomorrow"}, {"Retry-After": "86400"})
    api.reply(200, {"choices": [{"message": {"content": "ok"}}]})
    p = make("openai", api.url, backoff_max=30)
    p._sleep = slept.append
    assert p.complete("m", MSGS, 0, 10).text == "ok"
    assert 30 <= slept[0] <= 33  # cap plus at most 10% jitter


@pytest.mark.parametrize("value", ["inf", "nan", "-inf"])
def test_retry_after_non_finite_is_ignored(value):
    from geo_eval.providers.base import parse_retry_after
    assert parse_retry_after(value) is None


@pytest.mark.parametrize("name,payload", [
    ("openai", {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}),
    ("openai", {"choices": [{"message": {"content": None}, "finish_reason": "content_filter"}]}),
    ("anthropic", {"content": [], "stop_reason": "max_tokens"}),
    ("gemini", {"candidates": [{"content": {"parts": [{"text": "x", "thought": True}]},
                                "finishReason": "MAX_TOKENS"}]}),
    ("gemini", {"candidates": [{"finishReason": "SAFETY"}]}),
    ("gemini", {"promptFeedback": {"blockReason": "SAFETY"}}),
])
def test_truncated_or_blocked_empty_response_is_not_retried(api, name, payload):
    api.reply(200, payload)
    with pytest.raises(ProviderError, match="empty response|blocked"):
        make(name, api.url, max_retries=3).complete("m", MSGS, 0, 10)
    assert len(api.requests) == 1  # one billed call, not max_retries + 1


def test_connection_dropped_mid_body_is_retried(monkeypatch):
    import http.client

    from geo_eval.providers import base
    calls = []

    class Opener:
        def open(self, req, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise http.client.IncompleteRead(b"{")

            class R:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self):
                    return json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            return R()

    monkeypatch.setattr(base, "_OPENER", Opener())
    assert make("openai", "http://127.0.0.1:9").complete("m", MSGS, 0, 10).text == "ok"
    assert len(calls) == 2
