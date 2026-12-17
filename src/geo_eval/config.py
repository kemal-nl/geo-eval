"""Study configuration: loading (TOML or JSON), defaults and validation.

All relative paths in a config file are resolved against the directory that
contains the file. See docs/configuration.md for the full reference.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from geo_eval import prompts as P
from geo_eval.providers import PRESETS, TYPES

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on Python 3.10 only
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

CONDITIONS = ("A", "B", "C")
INSTRUCTIONS = ("generic", "typed")
PROVIDER_KEYS = {"type", "base_url", "base_url_env", "api_key_env", "max_tokens_param", "extra_body", "headers",
                 "requests_per_minute", "timeout", "max_retries", "backoff_base", "backoff_max", "api_version",
                 "flag_words", "max_issues"}
SECRET_HEADERS = {"authorization", "x-api-key", "x-goog-api-key", "api-key", "proxy-authorization", "cookie"}
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ConfigError(ValueError):
    pass


@dataclass
class ModelSpec:
    alias: str
    provider: str
    model: str
    supports_temperature: bool = True
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    extra_body: dict[str, Any] = field(default_factory=dict)

    def cost(self, usage: dict[str, Any]) -> float | None:
        if self.input_price_per_mtok is None or self.output_price_per_mtok is None:
            return None
        pt, ct = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if pt is None or ct is None:
            return None
        return (pt * self.input_price_per_mtok + ct * self.output_price_per_mtok) / 1e6


@dataclass
class Prompts:
    system: str = P.DEFAULT_SYSTEM
    writer: str = P.DEFAULT_WRITER
    audit_same: str = P.DEFAULT_AUDIT_SAME
    audit_fresh: str = P.DEFAULT_AUDIT_FRESH
    format: str = P.DEFAULT_FORMAT
    typed: str | None = None  # None = built from the dataset's categories
    vars: dict[str, str] = field(default_factory=dict)


@dataclass
class OutputSchema:
    issues_key: str = "issues"
    quote_key: str = "quote"
    problem_key: str = "problem"
    verdict_key: str = "verdict"
    publish_values: list[str] = field(default_factory=lambda: ["publish"])
    revise_values: list[str] = field(default_factory=lambda: ["revise"])
    parse_mode: str = "lenient"   # "lenient" or "strict" (the reference study's original parser)


@dataclass
class Study:
    path: pathlib.Path
    name: str
    description: str = ""
    archived: bool = False
    # dataset
    sources_dir: pathlib.Path = pathlib.Path("cases")
    facts_dir: pathlib.Path = pathlib.Path("cases")
    source_glob: str = "*.md"
    rules_file: pathlib.Path | None = None
    # outputs
    output_dir: pathlib.Path = pathlib.Path("results")
    report_dir: pathlib.Path = pathlib.Path("results/report")
    labels_file: pathlib.Path = pathlib.Path("results/labels.csv")
    catches_file: pathlib.Path = pathlib.Path("results/catches.csv")
    # models + experiment
    providers: dict[str, dict[str, Any]] = field(default_factory=dict)
    models: dict[str, ModelSpec] = field(default_factory=dict)
    writers: list[str] = field(default_factory=list)
    auditors: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=lambda: list(CONDITIONS))
    instructions: list[str] = field(default_factory=lambda: list(INSTRUCTIONS))
    reps: int = 1
    writer_temperature: float | None = 0.7
    audit_temperature: float | None = 0.0
    writer_max_tokens: int = 4000
    audit_max_tokens: int = 6000
    workers: int = 4
    prompts: Prompts = field(default_factory=Prompts)
    schema: OutputSchema = field(default_factory=OutputSchema)

    @property
    def root(self) -> pathlib.Path:
        return self.path.parent

    @property
    def texts_dir(self) -> pathlib.Path:
        return self.output_dir / "texts"

    @property
    def audits_dir(self) -> pathlib.Path:
        return self.output_dir / "audits"


def read_config_file(path: pathlib.Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".json":
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ConfigError(f"{path}: invalid JSON: {e}") from None
    if path.suffix == ".toml":
        if tomllib is None:
            raise ConfigError("reading TOML on Python < 3.11 needs 'tomli' (pip install tomli), "
                              "or use a .json config")
        try:
            return tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: invalid TOML: {e}") from None
    raise ConfigError(f"{path}: config must be .toml or .json")


_SECTIONS = {"study", "dataset", "outputs", "providers", "models", "experiment", "prompts", "output_schema"}


def _check_keys(d: dict, allowed: set[str], where: str, errors: list[str]) -> None:
    for k in d:
        if k not in allowed:
            errors.append(f"[{where}] unknown key {k!r}")


def load_study(path: str | pathlib.Path) -> Study:
    path = pathlib.Path(path).resolve()
    raw = read_config_file(path)
    errors: list[str] = []
    _check_keys(raw, _SECTIONS, "top level", errors)
    base = path.parent

    def p(value: str | None, default: pathlib.Path) -> pathlib.Path:
        return (base / value).resolve() if value else default

    st = raw.get("study", {})
    _check_keys(st, {"name", "description", "archived"}, "study", errors)
    ds = raw.get("dataset", {})
    _check_keys(ds, {"sources", "facts", "source_glob", "rules"}, "dataset", errors)
    out = raw.get("outputs", {})
    _check_keys(out, {"dir", "report_dir", "labels", "catches"}, "outputs", errors)

    output_dir = p(out.get("dir"), base / "results")
    sources = p(ds.get("sources"), base / "cases")
    study = Study(
        path=path,
        name=st.get("name") or path.stem,
        description=st.get("description", ""),
        archived=bool(st.get("archived", False)),
        sources_dir=sources,
        facts_dir=p(ds.get("facts"), sources),
        source_glob=ds.get("source_glob", "*.md"),
        rules_file=p(ds.get("rules"), None) if ds.get("rules") else None,  # type: ignore[arg-type]
        output_dir=output_dir,
        report_dir=p(out.get("report_dir"), output_dir / "report"),
        labels_file=p(out.get("labels"), output_dir / "labels.csv"),
        catches_file=p(out.get("catches"), output_dir / "catches.csv"),
    )

    # providers
    provs = raw.get("providers", {})
    for name, s in provs.items():
        if not isinstance(s, dict):
            errors.append(f"[providers.{name}] must be a table")
            continue
        if name not in PRESETS and "type" not in s:
            errors.append(f"[providers.{name}] is not a built-in preset; set type = one of {sorted(TYPES)}")
        elif s.get("type", PRESETS.get(name, {}).get("type")) not in TYPES:
            errors.append(f"[providers.{name}] unknown type {s.get('type')!r}")
        for k in s:
            if k.lower() in ("api_key", "key", "token", "secret", "password"):
                errors.append(f"[providers.{name}] {k!r}: never put API keys in config files; "
                              f"use api_key_env and an environment variable")
            elif k not in PROVIDER_KEYS:
                errors.append(f"[providers.{name}] unknown key {k!r} (allowed: {sorted(PROVIDER_KEYS)})")
        for h in (s.get("headers") or {}):
            if h.lower() in SECRET_HEADERS or "key" in h.lower() or "token" in h.lower():
                errors.append(f"[providers.{name}] header {h!r} looks like a credential; credentials must come "
                              f"from api_key_env")
        url = str(s.get("base_url", ""))
        if re.search(r"//[^/]*@", url) or re.search(r"[?&](key|api_key|token)=", url, re.I):
            errors.append(f"[providers.{name}] base_url contains credentials; use api_key_env")
    study.providers = provs

    # models
    for alias, m in raw.get("models", {}).items():
        where = f"models.{alias}"
        if not isinstance(m, dict):
            errors.append(f"[{where}] must be a table")
            continue
        _check_keys(m, {"provider", "model", "supports_temperature", "input_price_per_mtok",
                        "output_price_per_mtok", "extra_body"}, where, errors)
        if not NAME_RE.match(alias) or "__" in alias:
            errors.append(f"[{where}] alias must match {NAME_RE.pattern} and not contain '__' "
                          f"(it is used in file names)")
        prov = m.get("provider")
        if not prov:
            errors.append(f"[{where}] 'provider' is required")
        elif prov not in PRESETS and prov not in provs:
            errors.append(f"[{where}] unknown provider {prov!r} (built-in: {sorted(PRESETS)}; "
                          f"or define [providers.{prov}])")
        if "<" in str(m.get("model", "")):
            errors.append(f"[{where}] replace the placeholder model id {m['model']!r} with a real one")
        study.models[alias] = ModelSpec(alias=alias, provider=prov or "", model=m.get("model", alias),
                                        supports_temperature=m.get("supports_temperature", True),
                                        input_price_per_mtok=m.get("input_price_per_mtok"),
                                        output_price_per_mtok=m.get("output_price_per_mtok"),
                                        extra_body=m.get("extra_body", {}))

    # experiment
    ex = raw.get("experiment", {})
    _check_keys(ex, {"writers", "auditors", "conditions", "instructions", "reps", "writer_temperature",
                     "audit_temperature", "writer_max_tokens", "audit_max_tokens", "workers"}, "experiment", errors)
    study.writers = list(ex.get("writers", list(study.models)))
    study.auditors = list(ex.get("auditors", study.writers))
    study.conditions = list(ex.get("conditions", CONDITIONS))
    study.instructions = list(ex.get("instructions", INSTRUCTIONS))
    for k in ("reps", "writer_max_tokens", "audit_max_tokens", "workers"):
        if k in ex:
            if not isinstance(ex[k], int) or ex[k] < 1:
                errors.append(f"[experiment] {k} must be a positive integer")
            else:
                setattr(study, k, ex[k])
    for k in ("writer_temperature", "audit_temperature"):
        if k in ex:
            setattr(study, k, ex[k])
    for label, items in (("writers", study.writers), ("auditors", study.auditors),
                         ("conditions", study.conditions), ("instructions", study.instructions)):
        if len(set(items)) != len(items):
            errors.append(f"[experiment] {label} contains duplicates")
    lowered: dict[str, str] = {}
    for alias in study.models:
        if alias.lower() in lowered:
            errors.append(f"[models] aliases {lowered[alias.lower()]!r} and {alias!r} differ only by case "
                          f"(they would collide as file names on macOS/Windows)")
        lowered[alias.lower()] = alias
    for a in study.writers + study.auditors:
        if a not in study.models:
            errors.append(f"[experiment] model {a!r} is not defined in [models]")
    for c in study.conditions:
        if c not in CONDITIONS:
            errors.append(f"[experiment] unknown condition {c!r} (A, B or C)")
    for i in study.instructions:
        if i not in INSTRUCTIONS:
            errors.append(f"[experiment] unknown instruction {i!r} (generic or typed)")
    if "C" in study.conditions and not any(a != w for w in study.writers for a in study.auditors):
        errors.append("[experiment] condition C needs at least one auditor different from a writer")
    if not study.writers:
        errors.append("no writer models: define [models] and [experiment].writers")

    # prompts
    pr = raw.get("prompts", {})
    _check_keys(pr, {"system", "writer", "audit_same", "audit_fresh", "format", "typed", "vars"}, "prompts", errors)
    study.prompts = Prompts(**{k: v for k, v in pr.items() if k in Prompts.__dataclass_fields__})
    if "{source}" not in study.prompts.writer:
        errors.append("[prompts] writer template must contain {source}")
    if "{text}" not in study.prompts.audit_fresh or "{source}" not in study.prompts.audit_fresh:
        errors.append("[prompts] audit_fresh template must contain {source} and {text}")

    sc = raw.get("output_schema", {})
    _check_keys(sc, set(OutputSchema.__dataclass_fields__), "output_schema", errors)
    study.schema = OutputSchema(**{k: v for k, v in sc.items() if k in OutputSchema.__dataclass_fields__})
    if study.schema.parse_mode not in ("lenient", "strict"):
        errors.append("[output_schema] parse_mode must be 'lenient' or 'strict'")

    if errors:
        raise ConfigError(f"{path}:\n  - " + "\n  - ".join(errors))
    return study
