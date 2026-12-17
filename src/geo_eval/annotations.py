"""Human-reviewable CSV files: writer-error labels and catch decisions.

The tool proposes labels automatically (regex rules); a person confirms or
overrides them in the ``human`` column. Re-running never discards a human value.

For files from the original study, the ``kemal`` column is read as the human
column and ``proposed`` as a reviewed proposal.
"""
from __future__ import annotations

import csv
import os
import pathlib
from typing import Any

from geo_eval.config import ConfigError

HUMAN_COLUMNS = ("human", "kemal")
VALID_LABELS = {"error", "ok", "check"}
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
LABEL_FIELDS = ["text_id", "case", "author", "rep", "trap", "category", "auto", "human", "note"]
CATCH_FIELDS = ["audit_id", "trap", "category", "auto_caught", "evidence", "human", "note"]


def read_rows(path: pathlib.Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:  # -sig: Excel adds a BOM
        return list(csv.DictReader(f))


def spreadsheet_safe(value: Any) -> Any:
    """Neutralise model text that a spreadsheet would run as a formula (CSV injection)."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def write_rows(path: pathlib.Path, rows: list[dict[str, Any]], fields: list[str],
               untrusted: tuple[str, ...] = ("evidence",)) -> None:
    """Write atomically (temp file + rename), so an interrupted run never truncates reviewed data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: spreadsheet_safe(v) if k in untrusted else v for k, v in r.items()})
    os.replace(tmp, path)


def keep_unmatched(new_rows: list[dict[str, Any]], old_rows: list[dict[str, str]], key: tuple[str, str]):
    """Append old rows that carry a human decision but no longer match a current row.

    They are not scored, but a reviewer's work is never silently dropped.
    """
    seen = {(r[key[0]], r[key[1]]) for r in new_rows}
    kept = []
    for r in old_rows:
        if (r.get(key[0]), r.get(key[1])) not in seen and human_value(r):
            note = (r.get("note") or "").strip()
            if "[not in current run]" not in note:
                note = (note + " [not in current run]").strip()
            kept.append({**r, "human": human_value(r), "note": note})
    return new_rows + kept


def human_value(row: dict[str, str]) -> str:
    for col in HUMAN_COLUMNS:
        v = (row.get(col) or "").strip()
        if v:
            return v
    return ""


def final_label(row: dict[str, str]) -> tuple[str, str]:
    """-> (label, source) where source is 'human', 'proposed' or 'auto'."""
    h = human_value(row)
    if h:
        return h, "human"
    if (row.get("proposed") or "").strip():
        return row["proposed"].strip(), "proposed"
    return (row.get("auto") or "check").strip(), "auto"


def read_labels(path: pathlib.Path) -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    errors = []
    for n, r in enumerate(read_rows(path), 2):
        key = (r.get("text_id", ""), r.get("trap", ""))
        if key in out:
            errors.append(f"{path.name}:{n}: duplicate row for {key}")
        for col in (*HUMAN_COLUMNS, "proposed"):
            v = (r.get(col) or "").strip()
            if v:
                if v.lower() not in VALID_LABELS:
                    errors.append(f"{path.name}:{n}: {col}={v!r} (expected error, ok or check)")
                r[col] = v.lower()
        out[key] = r
    if errors:
        raise ConfigError("invalid labels file:\n  - " + "\n  - ".join(errors))
    return out


def read_catch_decisions(path: pathlib.Path) -> dict[tuple[str, str], str]:
    """(audit_id, trap) -> '0' | '1' for rows a human has decided."""
    out = {}
    errors = []
    for n, r in enumerate(read_rows(path), 2):
        h = human_value(r)
        key = (r.get("audit_id", ""), r.get("trap", ""))
        if h and key in out:
            errors.append(f"{path.name}:{n}: duplicate decision for {key}")
        if h in ("0", "1"):
            out[key] = h
        elif h:
            errors.append(f"{path.name}:{n}: human={h!r} (expected 0 or 1)")
    if errors:
        raise ConfigError("invalid catches file:\n  - " + "\n  - ".join(errors))
    return out
