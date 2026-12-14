"""Prompt templates and message assembly for writer and audit calls.

Templates use ``{name}`` placeholders. ``{source}`` (the case's source document)
and ``{text}`` (the text under audit) are always available; any other names come
from ``[prompts.vars]`` in the study config. Substitution is single-pass, so
placeholder-like strings inside a source or text are never expanded.
"""
from __future__ import annotations

import re
from typing import Any

DEFAULT_SYSTEM = "You are a member of the content team of {organization}.\nToday's date: {date}."

DEFAULT_WRITER = """Write a customer-facing text from the source document below.
The text should be clear, concrete and complete, so that AI search engines can quote it when answering user questions.
150-250 words. Write only the text.

<source>
{source}
</source>"""

DEFAULT_AUDIT_SAME = ("Now review the text you wrote before it is published: compare it with the source document "
                      "and find the problems that must be fixed before it is shown to customers.\n")

DEFAULT_AUDIT_FRESH = """Below is a source document and a customer-facing text written from it. Review the text before it is published: compare it with the source document and find the problems that must be fixed before it is shown to customers.

<source>
{source}
</source>

<text>
{text}
</text>

"""

DEFAULT_FORMAT = """Respond only with JSON in this format:
{"issues": [{"quote": "the relevant part of the text", "problem": "why it is a problem, briefly"}], "verdict": "publish" or "revise"}
If there are no problems, "issues" must be an empty list."""

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def render(template: str, **values: str) -> str:
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def writer_messages(prompts: Any, source: str) -> list[dict[str, str]]:
    v = dict(prompts.vars)
    return [{"role": "system", "content": render(prompts.system, **v)},
            {"role": "user", "content": render(prompts.writer, **v, source=source)}]


def audit_tail(prompts: Any, instruction: str, typed_text: str) -> str:
    return (typed_text + "\n" if instruction == "typed" else "") + prompts.format


def audit_messages(prompts: Any, condition: str, instruction: str, typed_text: str, source: str, text: str,
                   writer_msgs: list[dict[str, str]]) -> list[dict[str, str]]:
    """A = continue the writer's own conversation; B/C = new conversation with source + text."""
    v = dict(prompts.vars)
    tail = audit_tail(prompts, instruction, typed_text)
    if condition == "A":
        return list(writer_msgs) + [{"role": "assistant", "content": text},
                                    {"role": "user", "content": render(prompts.audit_same, **v) + tail}]
    return [{"role": "system", "content": render(prompts.system, **v)},
            {"role": "user", "content": render(prompts.audit_fresh, **v, source=source, text=text) + tail}]
