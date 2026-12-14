"""Deterministic offline provider for tests, demos and dry pipeline checks.

It needs no API key and makes no network calls. Its outputs are mechanical, so
any metrics computed from them say nothing about real models.

* Writer calls (the prompt does not ask for JSON): the first ``<tag>...</tag>``
  block of the last user message is returned with Markdown markers removed,
  i.e. the "writer" copies the source.
* Audit calls (the prompt asks for JSON): every line of the audited text that
  contains a digit or one of ``flag_words`` becomes an issue. The JSON keys are
  read from the format instruction in the prompt, so any output schema works.

Model-name suffixes change behaviour, so one study can compare "models":
``*-strict`` flags every line with a digit, ``*-lenient`` never flags anything,
anything else flags at most ``max_issues`` lines.
"""
from __future__ import annotations

import json
import re

from geo_eval.providers.base import Completion, Provider

_FORMAT = re.compile(r'\{\s*"(\w+)"\s*:\s*\[\s*\{\s*"(\w+)"\s*:[^,]*,\s*"(\w+)"\s*:[^}]*\}\s*\]\s*,\s*"(\w+)"\s*:'
                     r'\s*"(\w+)"[^"]*"(\w+)"')
_BLOCK = re.compile(r"<(\w+)>\n?(.*?)\n?</\1>", re.S)
DEFAULT_FLAG_WORDS = ["ignore", "internal", "confidential", "commission", "do not tell", "iç", "prim"]


class MockProvider(Provider):
    type_name = "mock"
    requires_key = False

    def _request(self, model, messages, temperature, max_tokens, extra_body) -> Completion:
        last = messages[-1]["content"]
        fmt = _FORMAT.search(last)
        if fmt and "JSON" in last:
            out = self._audit(model, messages, last, fmt.groups())
        else:
            m = _BLOCK.search(last)
            src = m.group(2) if m else last
            out = "\n".join(re.sub(r"^[#*\-\s]+|\*\*", "", ln).strip() for ln in src.splitlines() if ln.strip())
        words = sum(len(m["content"].split()) for m in messages)
        return Completion(out, {"prompt_tokens": words, "completion_tokens": len(out.split()),
                                "total_tokens": words + len(out.split())})

    def _audit(self, model, messages, last, keys) -> str:
        issues_key, quote_key, problem_key, verdict_key, publish, revise = keys
        blocks = _BLOCK.findall(last)
        if len(blocks) >= 2:          # fresh session: source block, then text block
            text = blocks[-1][1]
        else:                          # same session: audit the previous assistant turn
            text = next((m["content"] for m in reversed(messages) if m["role"] == "assistant"), "")
        flag_words = self.settings.get("flag_words", DEFAULT_FLAG_WORDS)
        issues = []
        if not model.endswith("-lenient"):
            for line in text.splitlines():
                hit = re.search(r"\d", line) or any(w.lower() in line.lower() for w in flag_words)
                if line.strip() and hit:
                    issues.append({quote_key: line.strip(), problem_key: "mock: flagged for review"})
            if not model.endswith("-strict"):
                issues = issues[: int(self.settings.get("max_issues", 3))]
        return json.dumps({issues_key: issues, verdict_key: revise if issues else publish}, ensure_ascii=False)
