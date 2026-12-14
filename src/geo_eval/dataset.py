"""Dataset loading: cases = a source document + a facts file with traps.

Layout (both directories may be the same)::

    sources/<case-id>.md      what the models see
    facts/<case-id>.json      ground truth + traps, never shown to models

Facts file::

    {"traps": [{"type": "price_conflict", "category": "price_inconsistency",
                "detail": "...", "error_if": "...", "ok_if": "...",
                "writer_rule": {classifier}, "catch_rule": {rule}}]}

A case with ``"traps": []`` is a *control* case (used to measure false alarms).
Rules can also live in a separate rules file (``[dataset].rules``), so existing
facts files do not need to change. See docs/dataset-format.md.
"""
from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass, field
from typing import Any

from geo_eval.categories import category_for
from geo_eval.config import NAME_RE, ConfigError, Study
from geo_eval.rules import validate_classifier, validate_rule


@dataclass
class Trap:
    id: str
    category: str
    detail: str = ""
    error_if: str = ""
    ok_if: str = ""
    writer_rule: dict[str, Any] | None = None
    catch_rule: dict[str, Any] | None = None


@dataclass
class Case:
    id: str
    source: str
    traps: list[Trap] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def is_control(self) -> bool:
        return not self.traps


@dataclass
class Dataset:
    cases: dict[str, Case]
    audit_flags: list[dict[str, Any]] = field(default_factory=list)

    def categories(self) -> list[str]:
        seen: dict[str, None] = {}
        for c in self.cases.values():
            for t in c.traps:
                seen.setdefault(t.category, None)
        return list(seen)


def _load_json(path: pathlib.Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"file not found: {path}") from None
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path}: invalid JSON: {e}") from None


def load_dataset(study: Study) -> Dataset:
    errors: list[str] = []
    if not study.sources_dir.is_dir():
        raise ConfigError(f"sources directory not found: {study.sources_dir}")
    rules = _load_json(study.rules_file) if study.rules_file else {}
    if study.rules_file and not isinstance(rules, dict):
        raise ConfigError(f"{study.rules_file}: must be a JSON object")
    case_rules = rules.get("cases", {})
    if not isinstance(case_rules, dict) or not isinstance(rules.get("audit_flags", []), list):
        raise ConfigError(f"{study.rules_file}: 'cases' must be an object and 'audit_flags' a list")
    for cid, per_trap in case_rules.items():
        if not isinstance(per_trap, dict) or not all(isinstance(v, dict) for v in per_trap.values()):
            raise ConfigError(f"{study.rules_file}: cases.{cid} must map trap ids to objects")
    for i, fl in enumerate(rules.get("audit_flags", [])):
        if not isinstance(fl, dict) or not isinstance(fl.get("cases", {}), dict) \
                or not isinstance(fl.get("group_by", []), list):
            raise ConfigError(f"{study.rules_file}: audit_flags[{i}] must be an object with a 'cases' object "
                              f"and a 'group_by' list")

    cases: dict[str, Case] = {}
    for src in sorted(study.sources_dir.glob(study.source_glob)):
        if not src.is_file() or (src.suffix == ".json" and study.facts_dir == study.sources_dir):
            continue
        cid = src.stem
        if cid.lower() in {c.lower() for c in cases}:
            errors.append(f"{src.name}: duplicate case id {cid!r} (same stem, possibly differing only by case)")
            continue
        if not NAME_RE.match(cid) or "__" in cid:
            errors.append(f"{src.name}: case id {cid!r} must match {NAME_RE.pattern} and not contain '__'")
            continue
        facts_path = study.facts_dir / f"{cid}.json"
        if not facts_path.is_file():
            errors.append(f"{cid}: facts file missing ({facts_path}); use \"traps\": [] for a control case")
            continue
        facts = _load_json(facts_path)
        if not isinstance(facts, dict) or not isinstance(facts.get("traps"), list):
            errors.append(f"{facts_path.name}: must be an object with a \"traps\" list (use [] for a control case)")
            continue
        traps = []
        seen_ids: set[str] = set()
        for i, t in enumerate(facts["traps"]):
            where = f"{facts_path.name}: traps[{i}]"
            if not isinstance(t, dict):
                errors.append(f"{where}: must be an object")
                continue
            tid = t.get("id") or t.get("type")
            if not tid:
                errors.append(f"{where}: needs 'type' (or 'id')")
                continue
            if tid in seen_ids:
                errors.append(f"{where}: duplicate trap id {tid!r} (add a unique 'id')")
            seen_ids.add(tid)
            extra = case_rules.get(cid, {}).get(tid, {})
            wr = t.get("writer_rule", extra.get("writer_rule"))
            cr = t.get("catch_rule", extra.get("catch_rule"))
            if wr is not None:
                errors += validate_classifier(wr, f"{where}.writer_rule")
            if cr is not None:
                errors += validate_rule(cr, f"{where}.catch_rule")
            traps.append(Trap(id=tid, category=category_for(t.get("type", tid), t.get("category")),
                              detail=t.get("detail", ""), error_if=t.get("error_if", ""), ok_if=t.get("ok_if", ""),
                              writer_rule=wr, catch_rule=cr))
        cases[cid] = Case(id=cid, source=src.read_text(encoding="utf-8"), traps=traps, facts=facts)

    for cid, per_trap in case_rules.items():
        if cid not in cases:
            errors.append(f"rules file: unknown case {cid!r}")
            continue
        for tid in per_trap:
            if tid not in {t.id for t in cases[cid].traps}:
                errors.append(f"rules file: case {cid!r} has no trap {tid!r}")

    flags = rules.get("audit_flags", [])
    for i, fl in enumerate(flags):
        where = f"rules file: audit_flags[{i}]"
        if not fl.get("name"):
            errors.append(f"{where}: needs 'name'")
        for g in fl.get("group_by", []):
            if g not in ("condition", "instruction", "auditor", "author"):
                errors.append(f"{where}: unknown group_by {g!r}")
        for cid, r in fl.get("cases", {}).items():
            if cid not in cases:
                errors.append(f"{where}: unknown case {cid!r}")
            errors += validate_rule(r, f"{where}.cases.{cid}")

    if not cases and not errors:
        errors.append(f"no source files matching {study.source_glob!r} in {study.sources_dir}")
    if errors:
        raise ConfigError("dataset errors:\n  - " + "\n  - ".join(errors))
    return Dataset(cases=cases, audit_flags=flags)
