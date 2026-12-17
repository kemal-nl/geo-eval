"""Generation (write) and review (audit) stages. Resumable: existing outputs are skipped.

write:  every case x writer x rep                         -> <output>/texts/<case>__<writer>__r<rep>.json
audit:  every text x instruction x condition, where
        A = the writer, continuing its own conversation
        B = the writer model in a fresh conversation
        C = every other auditor model, fresh conversation  -> <output>/audits/<text>__<cond>__<auditor>__<instr>.json
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import pathlib
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from geo_eval import prompts as P
from geo_eval.categories import typed_instruction
from geo_eval.config import Study
from geo_eval.dataset import Dataset
from geo_eval.providers import Provider, build

log = logging.getLogger("geo_eval.runner")


# -- result file helpers (also read files written by the original scripts) -------------
def record_case(d: dict[str, Any]) -> str:
    return d.get("case") or d["card"]


def record_text(d: dict[str, Any]) -> str:
    return d["text"] if "text" in d else d["metin"]


def load_records(directory: pathlib.Path) -> list[tuple[str, dict[str, Any]]]:
    return [(f.stem, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(directory.glob("*.json"))]


def save_json(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)  # atomic: an interrupted run never leaves a half-written result


def text_in_scope(study: Study, dataset: Dataset, t: dict[str, Any]) -> bool:
    """Only records that belong to the current config are scored (e.g. after reps or models change)."""
    return record_case(t) in dataset.cases and t["author"] in study.writers and int(t["rep"]) <= study.reps


def audit_in_scope(study: Study, a: dict[str, Any], texts: dict[str, Any]) -> bool:
    tid = f"{record_case(a)}__{a['author']}__r{a['rep']}"
    if tid not in texts or a["condition"] not in study.conditions or a["instruction"] not in study.instructions:
        return False
    if a["condition"] in ("A", "B"):
        return a["auditor"] == a["author"]
    return a["auditor"] in study.auditors and a["auditor"] != a["author"]


def typed_text(study: Study, dataset: Dataset) -> str:
    return study.prompts.typed if study.prompts.typed is not None else typed_instruction(dataset.categories())


@dataclass
class Job:
    kind: str           # "write" | "audit"
    out: pathlib.Path
    model: str          # alias
    fn: Callable[[], dict[str, Any]]


class Runner:
    def __init__(self, study: Study, dataset: Dataset):
        self.study, self.dataset = study, dataset
        self._providers: dict[str, Provider] = {}
        self._lock = threading.Lock()

    def provider(self, name: str) -> Provider:
        with self._lock:
            if name not in self._providers:
                self._providers[name] = build(name, self.study.providers.get(name))
            return self._providers[name]

    def call(self, alias: str, messages: list[dict[str, str]], temperature: float | None, max_tokens: int):
        spec = self.study.models[alias]
        prov = self.provider(spec.provider)
        c = prov.complete(spec.model, messages, temperature if spec.supports_temperature else None,
                          max_tokens, spec.extra_body)
        meta = {"provider": spec.provider, "model": spec.model, "latency_s": c.latency_s,
                "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        return c.text, c.usage, meta

    # -- planning ----------------------------------------------------------------------
    def plan_write(self) -> list[Job]:
        s = self.study
        jobs = []
        for cid, case in self.dataset.cases.items():
            for w in s.writers:
                for rep in range(1, s.reps + 1):
                    out = s.texts_dir / f"{cid}__{w}__r{rep}.json"
                    if not out.exists():
                        jobs.append(Job("write", out, w, self._write_fn(case.id, case.source, w, rep, out)))
        return jobs

    def _write_fn(self, cid: str, source: str, writer: str, rep: int, out: pathlib.Path):
        def fn():
            msgs = P.writer_messages(self.study.prompts, source)
            text, usage, meta = self.call(writer, msgs, self.study.writer_temperature, self.study.writer_max_tokens)
            rec = {"case": cid, "author": writer, "rep": rep, "messages": msgs, "text": text, "usage": usage, **meta}
            save_json(out, rec)
            return rec
        return fn

    def plan_audit(self, assume_texts: bool = False, include_existing: bool = False) -> list[Job]:
        """Audit jobs for every existing text (or every planned text, for a dry run)."""
        s = self.study
        typed = typed_text(s, self.dataset)
        texts: list[tuple[str, dict[str, Any] | None]] = []
        if assume_texts:
            texts = [(f"{cid}__{w}__r{r}", {"case": cid, "author": w}) for cid in self.dataset.cases
                     for w in s.writers for r in range(1, s.reps + 1)]
        elif s.texts_dir.is_dir():
            texts = [(k, t) for k, t in load_records(s.texts_dir) if text_in_scope(s, self.dataset, t)]
        jobs = []
        for stem, t in texts:
            author = t["author"]
            if record_case(t) not in self.dataset.cases:
                log.warning("skipping text %s: case not in dataset", stem)
                continue
            pairs = []
            for instr in s.instructions:
                if "A" in s.conditions:
                    pairs.append(("A", author, instr))
                if "B" in s.conditions:
                    pairs.append(("B", author, instr))
                if "C" in s.conditions:
                    pairs += [("C", a, instr) for a in s.auditors if a != author]
            for cond, auditor, instr in pairs:
                if auditor not in s.models:
                    log.warning("skipping audit by %s: model not defined in this config", auditor)
                    continue
                out = s.audits_dir / f"{stem}__{cond}__{auditor}__{instr}.json"
                if include_existing or not out.exists():
                    jobs.append(Job("audit", out, auditor, self._audit_fn(t, cond, auditor, instr, typed, out)))
        return jobs

    def _audit_fn(self, t, cond, auditor, instr, typed, out):
        def fn():
            case = self.dataset.cases[record_case(t)]
            msgs = P.audit_messages(self.study.prompts, cond, instr, typed, case.source, record_text(t),
                                    t["messages"])
            raw, usage, meta = self.call(auditor, msgs, self.study.audit_temperature, self.study.audit_max_tokens)
            rec = {"case": case.id, "author": t["author"], "rep": t["rep"], "condition": cond, "auditor": auditor,
                   "instruction": instr, "messages": msgs, "raw": raw, "usage": usage, **meta}
            save_json(out, rec)
            return rec
        return fn

    def stale_outputs(self) -> list[str]:
        """Existing texts/audits that were produced with other prompts or another model id than the config says.

        Resuming would silently mix them with new outputs, so `run` refuses unless --force.
        """
        s, out = self.study, []
        if not s.texts_dir.is_dir():
            return out
        for stem, t in load_records(s.texts_dir):
            if not text_in_scope(s, self.dataset, t):
                continue
            case = self.dataset.cases[record_case(t)]
            if t.get("messages") != P.writer_messages(s.prompts, case.source):
                out.append(f"{stem}: written with a different prompt or source")
            elif t.get("model") and t["model"] != s.models[t["author"]].model:
                out.append(f"{stem}: written by model {t['model']!r}, config now says {s.models[t['author']].model!r}")
        if s.audits_dir.is_dir():
            texts = {k: t for k, t in load_records(s.texts_dir) if text_in_scope(s, self.dataset, t)}
            typed = typed_text(s, self.dataset)
            for stem, a in load_records(s.audits_dir):
                t = texts.get(f"{record_case(a)}__{a['author']}__r{a['rep']}")
                if t is None or not audit_in_scope(s, a, texts):
                    continue
                spec = s.models[a["auditor"]]
                if a.get("model") and a["model"] != spec.model:
                    out.append(f"{stem}: audited by model {a['model']!r}, config now says {spec.model!r}")
                elif "messages" in a:  # files from the original scripts did not store audit prompts
                    case = self.dataset.cases[record_case(a)]
                    want = P.audit_messages(s.prompts, a["condition"], a["instruction"], typed, case.source,
                                            record_text(t), t["messages"])
                    if a["messages"] != want:
                        out.append(f"{stem}: audited with a different prompt")
        return out

    # -- execution ---------------------------------------------------------------------
    def execute(self, jobs: list[Job], workers: int | None = None,
                progress: Callable[[str], None] = print) -> tuple[int, list[str]]:
        workers = workers or self.study.workers
        done, errors = 0, []
        if not jobs:
            return 0, []
        with ThreadPoolExecutor(workers) as ex:
            futs = {ex.submit(j.fn): j for j in jobs}
            for i, fu in enumerate(as_completed(futs), 1):
                j = futs[fu]
                try:
                    fu.result()
                    done += 1
                except Exception as e:  # noqa: BLE001 - report and keep going; reruns resume
                    errors.append(f"{j.out.name}: {e}")
                    log.error("%s failed: %s", j.out.name, e)
                if i == len(jobs) or i % max(10, len(jobs) // 10) == 0:
                    progress(f"  {j.kind}: {i}/{len(jobs)} done ({len(errors)} errors)")
        return done, errors
