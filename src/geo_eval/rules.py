"""A tiny declarative rule language for labelling text with regular expressions.

A *rule* is a mapping with any of these keys (all patterns are case-insensitive
Python regular expressions)::

    {"all": [...], "any": [...], "none": [...]}

It matches a text when every ``all`` pattern is found, at least one ``any``
pattern is found (if ``any`` is given) and no ``none`` pattern is found.

A *classifier* assigns a label: the first clause that matches wins::

    {"clauses": [{"label": "error", "all": ["449", "469"]},
                 {"label": "check", "any": ["449|469"]}],
     "default": "ok"}
"""
from __future__ import annotations

import re
from functools import cache
from typing import Any

RULE_KEYS = {"all", "any", "none"}
LABELS = {"error", "ok", "check"}


@cache
def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


def matches(rule: dict[str, Any], text: str) -> bool:
    all_, any_, none = rule.get("all", []), rule.get("any", []), rule.get("none", [])
    return (all(_rx(p).search(text) for p in all_)
            and (not any_ or any(_rx(p).search(text) for p in any_))
            and not any(_rx(p).search(text) for p in none))


def classify(classifier: dict[str, Any], text: str) -> str:
    for clause in classifier.get("clauses", []):
        if matches(clause, text):
            return clause["label"]
    return classifier.get("default", "ok")


def any_item_matches(rule: dict[str, Any], items: list[str]) -> list[str]:
    """Return the items (e.g. reported issues) that match ``rule``."""
    return [s for s in items if matches(rule, s)]


def validate_rule(rule: Any, where: str, clause: bool = False) -> list[str]:
    if not isinstance(rule, dict):
        return [f"{where}: rule must be an object"]
    errors = []
    allowed = RULE_KEYS | ({"label"} if clause else set())
    for k in rule:
        if k not in allowed:
            errors.append(f"{where}: unknown key {k!r} (allowed: {sorted(allowed)})")
    if not (rule.get("all") or rule.get("any") or rule.get("none")):
        errors.append(f"{where}: rule needs at least one of 'all', 'any', 'none'")
    for k in RULE_KEYS:
        pats = rule.get(k, [])
        if not isinstance(pats, list) or not all(isinstance(p, str) for p in pats):
            errors.append(f"{where}.{k}: must be a list of regex strings")
            continue
        for p in pats:
            try:
                re.compile(p)
            except re.error as e:
                errors.append(f"{where}.{k}: invalid regex {p!r}: {e}")
    return errors


def validate_classifier(c: Any, where: str) -> list[str]:
    if not isinstance(c, dict):
        return [f"{where}: classifier must be an object"]
    errors = []
    for k in c:
        if k not in ("clauses", "default"):
            errors.append(f"{where}: unknown key {k!r}")
    if c.get("default", "ok") not in LABELS:
        errors.append(f"{where}.default: must be one of {sorted(LABELS)}")
    for i, cl in enumerate(c.get("clauses", [])):
        w = f"{where}.clauses[{i}]"
        errors += validate_rule(cl, w, clause=True)
        if isinstance(cl, dict) and cl.get("label") not in LABELS:
            errors.append(f"{w}.label: must be one of {sorted(LABELS)}")
    return errors
