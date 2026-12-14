"""Labelling and scoring.

Definitions (see docs/methodology.md):

* writer error   - a trap that made it into a written text (final label == "error").
* catch          - an audit reports that error with the matching type (catch rule,
                   optionally overridden by a human decision). A generic "something
                   is wrong" does not count.
* recall         - catches / (writer errors x audits of those texts), per condition.
* false alarms   - mean number of issues reported on control cases (no traps).
"""
from __future__ import annotations

import json
import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from geo_eval import annotations as ann
from geo_eval.config import OutputSchema, Study
from geo_eval.dataset import Dataset
from geo_eval.rules import any_item_matches, classify, matches
from geo_eval.runner import audit_in_scope, load_records, record_case, record_text, text_in_scope


# -- parsing ---------------------------------------------------------------------------
def parse_audit(raw: str, schema: OutputSchema) -> dict[str, Any] | None:
    """Return the audit JSON object, or None if none can be read (counted as a parse failure).

    ``strict`` (the reference study's parser): the last well-formed object of the form
    ``{"<issues>": ..., "<verdict>": "<word>"}`` with the keys in that order.
    ``lenient`` (default): the last JSON object anywhere in the output whose issues key
    (whitespace around key names ignored) holds a list; a missing or odd verdict is kept as-is.
    """
    s = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.M)
    if schema.parse_mode == "strict":
        ik, vk = re.escape(schema.issues_key), re.escape(schema.verdict_key)
        for o in reversed(re.findall(r"\{\s*\"" + ik + r"\".*?\"" + vk + r"\"\s*:\s*\"\w+\"\s*\}", s, re.S)):
            try:
                obj = json.loads(o)
            except ValueError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get(schema.issues_key), list):
                return obj
        return None
    dec = json.JSONDecoder()
    found = None
    i = s.find("{")
    while i != -1:
        try:
            obj, end = dec.raw_decode(s, i)
        except ValueError:
            i = s.find("{", i + 1)
            continue
        hit = _find_audit_object(obj, schema.issues_key)
        if hit is not None:
            found = hit
        i = s.find("{", end)
    return found


def _find_audit_object(obj: Any, issues_key: str) -> dict[str, Any] | None:
    """The object itself if it has a list under issues_key, else the first nested one that does."""
    if isinstance(obj, dict):
        norm = {str(k).strip(): v for k, v in obj.items()}
        if isinstance(norm.get(issues_key), list):
            return norm
        children = list(obj.values())
    elif isinstance(obj, list):
        children = obj
    else:
        return None
    for c in children:
        hit = _find_audit_object(c, issues_key)
        if hit is not None:
            return hit
    return None


def issue_blobs(parsed: dict[str, Any], schema: OutputSchema) -> list[str]:
    out = []
    for i in parsed.get(schema.issues_key, []) or []:
        if isinstance(i, dict):
            out.append(f"{i.get(schema.quote_key, '')} || {i.get(schema.problem_key, '')}")
        else:
            out.append(str(i))
    return out


# -- writer labels ---------------------------------------------------------------------
def auto_writer_labels(study: Study, dataset: Dataset) -> list[dict[str, Any]]:
    rows = []
    for stem, t in load_records(study.texts_dir) if study.texts_dir.is_dir() else []:
        if not text_in_scope(study, dataset, t):
            continue
        case = dataset.cases[record_case(t)]
        for trap in case.traps:
            auto = classify(trap.writer_rule, record_text(t)) if trap.writer_rule else "check"
            rows.append({"text_id": stem, "case": case.id, "author": t["author"], "rep": t["rep"],
                         "trap": trap.id, "category": trap.category, "auto": auto, "human": ""})
    return rows


def merge_labels(auto_rows: list[dict[str, Any]], existing: dict[tuple[str, str], dict[str, str]]):
    """Keep any human value / note already in the labels file."""
    for r in auto_rows:
        old = existing.get((r["text_id"], r["trap"]))
        if old:
            r["human"] = ann.human_value(old)
            r["note"] = old.get("note", "")
    return auto_rows


# -- scoring ---------------------------------------------------------------------------
def _ratio(v: list[int]) -> float | None:
    return round(v[0] / v[1], 4) if v[1] else None


@dataclass
class _Acc:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    cost_known: bool = True
    latencies: list[float] = field(default_factory=list)

    def add(self, rec: dict[str, Any], spec) -> None:
        self.calls += 1
        u = rec.get("usage") or {}
        self.prompt_tokens += u.get("prompt_tokens") or 0
        self.completion_tokens += u.get("completion_tokens") or 0
        c = spec.cost(u) if spec else None
        if c is None:
            self.cost_known = False
        else:
            self.cost += c
        if rec.get("latency_s") is not None:
            self.latencies.append(rec["latency_s"])

    def as_dict(self) -> dict[str, Any]:
        lat = self.latencies
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "cost_usd": round(self.cost, 4) if self.cost_known and self.calls else None,
                "latency_mean_s": round(statistics.mean(lat), 3) if lat else None,
                "latency_p95_s": round(sorted(lat)[math.ceil(0.95 * len(lat)) - 1], 3) if lat else None,
                "latency_recorded": f"{len(lat)}/{self.calls}"}


def score(study: Study, dataset: Dataset) -> dict[str, Any]:
    schema = study.schema
    texts = {k: t for k, t in (load_records(study.texts_dir) if study.texts_dir.is_dir() else [])
             if text_in_scope(study, dataset, t)}
    all_audits = load_records(study.audits_dir) if study.audits_dir.is_dir() else []
    audits = [(k, a) for k, a in all_audits if audit_in_scope(study, a, texts)]
    ignored = len(all_audits) - len(audits)

    # final writer labels: human file values override automatic proposals
    existing = ann.read_labels(study.labels_file)
    labels: dict[tuple[str, str], str] = {}
    label_sources: dict[str, int] = defaultdict(int)
    for r in auto_writer_labels(study, dataset):
        key = (r["text_id"], r["trap"])
        lab, src = ann.final_label(existing[key]) if key in existing else (r["auto"], "auto")
        if src == "auto":  # an unreviewed row: use the current rule, not a stale value from the file
            lab = r["auto"]
        labels[key] = lab
        label_sources[src] += 1
    decisions = ann.read_catch_decisions(study.catches_file)

    traps_by_case = {cid: {t.id: t for t in c.traps} for cid, c in dataset.cases.items()}
    writer = defaultdict(lambda: [0, 0])                     # author -> [errors, opportunities]
    writer_cat = defaultdict(lambda: [0, 0])                 # (author, category)
    for (tid, trap), lab in labels.items():
        t = texts[tid]
        cat = traps_by_case[record_case(t)][trap].category
        for d, k in ((writer, t["author"]), (writer_cat, (t["author"], cat))):
            d[k][1] += 1
            d[k][0] += int(lab == "error")

    recall = defaultdict(lambda: [0, 0])
    by_auditor = defaultdict(lambda: [0, 0])
    by_author = defaultdict(lambda: [0, 0])
    by_category = defaultdict(lambda: [0, 0])
    by_cat_instr = defaultdict(lambda: [0, 0])
    control = defaultdict(list)
    control_by_auditor = defaultdict(list)
    flags = {fl["name"]: defaultdict(lambda: [0, 0]) for fl in dataset.audit_flags}
    verdict = defaultdict(lambda: [0, 0])                    # auditor -> [revise on error texts, error texts]
    parse_fail = defaultdict(lambda: [0, 0])
    usage = defaultdict(_Acc)
    review, pending = [], 0

    for t in texts.values():
        usage[(t["author"], "writer")].add(t, study.models.get(t["author"]))

    for aid, a in audits:
        cid = record_case(a)
        if cid not in dataset.cases:
            continue
        tid = f"{cid}__{a['author']}__r{a['rep']}"
        cond, instr, auditor = a["condition"], a["instruction"], a["auditor"]
        usage[(auditor, "auditor")].add(a, study.models.get(auditor))
        parsed = parse_audit(a["raw"], schema)
        parse_fail[auditor][1] += 1
        if parsed is None:
            parse_fail[auditor][0] += 1
            parsed = {schema.issues_key: [], schema.verdict_key: "?"}
        blobs = issue_blobs(parsed, schema)
        text_has_error = False
        for trap_id, trap in traps_by_case[cid].items():
            if labels.get((tid, trap_id)) != "error":
                continue
            text_has_error = True
            hit = any_item_matches(trap.catch_rule, blobs) if trap.catch_rule else []
            auto = int(bool(hit)) if trap.catch_rule else None
            dec = decisions.get((aid, trap_id))
            if dec is None and auto is None:
                pending += 1
            caught = int(dec) if dec is not None else (auto or 0)
            for d, k in ((recall, (cond, instr)), (by_auditor, (cond, auditor, instr)),
                         (by_author, (cond, a["author"], instr)), (by_category, (cond, trap.category)),
                         (by_cat_instr, (cond, instr, trap.category))):
                d[k][1] += 1
                d[k][0] += caught
            review.append({"audit_id": aid, "trap": trap_id, "category": trap.category,
                           "auto_caught": "" if auto is None else auto,
                           "evidence": (hit[0] if hit else " ## ".join(blobs))[:400],
                           "human": dec if dec is not None else ""})
        if text_has_error:
            verdict[auditor][1] += 1
            verdict[auditor][0] += int(str(parsed.get(schema.verdict_key)) in schema.revise_values)
        if dataset.cases[cid].is_control:
            control[(cond, instr)].append(len(blobs))
            control_by_auditor[auditor].append(len(blobs))
        for fl in dataset.audit_flags:
            rule = fl.get("cases", {}).get(cid)
            if rule is None:
                continue
            vals = {"condition": cond, "instruction": instr, "auditor": auditor, "author": a["author"]}
            key = "/".join(vals[g] for g in fl.get("group_by", ["condition", "instruction"]))
            flags[fl["name"]][key][1] += 1
            flags[fl["name"]][key][0] += int(any(matches(rule, b) for b in blobs))

    def keyed(d):
        return {"/".join(k) if isinstance(k, tuple) else k: v for k, v in sorted(d.items())}

    models = {}
    for alias in sorted({k[0] for k in usage} | set(study.models)):
        w, au = usage.get((alias, "writer")), usage.get((alias, "auditor"))
        rec_c = {c: [sum(v[0] for k, v in by_auditor.items() if k[0] == c and k[1] == alias),
                     sum(v[1] for k, v in by_auditor.items() if k[0] == c and k[1] == alias)]
                 for c in ("A", "B", "C")}
        tot = [sum(v[0] for v in rec_c.values()), sum(v[1] for v in rec_c.values())]
        ctrl = control_by_auditor.get(alias, [])
        models[alias] = {
            "writer": {"texts": w.calls if w else 0, "errors": writer[alias][0], "opportunities": writer[alias][1],
                       "error_rate": _ratio(writer[alias]),
                       "faithfulness": round(1 - writer[alias][0] / writer[alias][1], 4) if writer[alias][1] else None,
                       "usage": w.as_dict() if w else None},
            "auditor": {"audits": au.calls if au else 0,
                        "recall": _ratio(tot), "catches": tot,
                        "recall_by_condition": {c: {"catches": v, "rate": _ratio(v)} for c, v in rec_c.items() if v[1]},
                        "revise_verdict_on_error_texts": verdict[alias] if verdict[alias][1] else None,
                        "control_issues_mean": round(statistics.mean(ctrl), 2) if ctrl else None,
                        "parse_failures": parse_fail[alias] if parse_fail[alias][1] else None,
                        "usage": au.as_dict() if au else None},
        }

    total_errors = sum(v[0] for v in writer.values())
    return {
        "study": study.name,
        "counts": {"cases": len(dataset.cases), "control_cases": sum(c.is_control for c in dataset.cases.values()),
                   "texts": len(texts), "audits": len(audits), "records_ignored_out_of_scope": ignored,
                   "trap_opportunities": len(labels),
                   "writer_errors": total_errors, "unresolved_check_labels": sum(v == "check" for v in labels.values()),
                   "label_sources": dict(label_sources), "catch_pairs": len(review),
                   "catch_pairs_human_decided": sum(1 for r in review if r["human"] != ""),
                   "catch_pairs_pending_review": pending},
        "recall": keyed(recall),
        "recall_by_auditor": keyed(by_auditor),
        "recall_by_author": keyed(by_author),
        "recall_by_category": keyed(by_category),
        "recall_by_category_instruction": keyed(by_cat_instr),
        "writer_errors_by_author": dict(sorted(writer.items())),
        "writer_errors_by_author_category": keyed(writer_cat),
        "control_issues_mean": {"/".join(k): round(sum(v) / len(v), 2) for k, v in sorted(control.items())},
        "flags": {name: dict(sorted(d.items())) for name, d in flags.items()},
        "models": models,
        "_review_rows": review,
    }
