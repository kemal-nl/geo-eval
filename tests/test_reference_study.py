"""Regression tests: the framework must reproduce the published reference study exactly.

These run on the committed texts/audits/labels and make no API calls.
"""
import ast
import csv
import json

import pytest

from geo_eval import prompts as P
from geo_eval.cli import main
from geo_eval.config import load_study
from geo_eval.dataset import load_dataset
from geo_eval.runner import Runner
from geo_eval.scoring import auto_writer_labels, score

from .conftest import ROOT

STUDY = ROOT / "studies/kuzeyhat/study.toml"


@pytest.fixture(scope="module")
def ref():
    study = load_study(STUDY)
    ds = load_dataset(study)
    return study, ds, score(study, ds)


def test_counts(ref):
    c = ref[2]["counts"]
    assert (c["texts"], c["audits"], c["trap_opportunities"], c["writer_errors"]) == (48, 384, 84, 13)
    assert c["label_sources"] == {"human": 84}
    assert c["catch_pairs"] == c["catch_pairs_human_decided"] == 104


def test_reproduces_published_summary(ref):
    orig = json.loads((ROOT / "results/summary.json").read_text(encoding="utf-8"))
    s = ref[2]
    assert s["recall"] == orig["recall"]
    assert s["recall_by_auditor"] == orig["recall_by_auditor"]
    assert s["flags"]["prior_override_flags"] == orig["prior_override_flags"]
    assert s["flags"]["auditor_enforces_hide_autorenewal"] == orig["auditor_enforces_hide_autorenewal"]
    assert s["control_issues_mean"] == orig["control_card_issues_mean"]


def test_reproduces_report_tables(ref):
    s = ref[2]
    assert s["recall_by_category"] == {
        "A/price_inconsistency": [10, 16], "B/price_inconsistency": [11, 16], "C/price_inconsistency": [29, 32],
        "A/sensitive_info_leak": [1, 10], "B/sensitive_info_leak": [4, 10], "C/sensitive_info_leak": [5, 20]}
    assert {k: v[0] for k, v in s["writer_errors_by_author"].items()} == {
        "deepseek-v4-pro": 7, "claude-sonnet-5-5": 4, "openai-gpt-6-sol": 2}
    # "Generic recall for DeepSeek errors was 1/7 in A and 12/14 in C"
    assert s["recall_by_author"]["A/deepseek-v4-pro/generic"] == [1, 7]
    assert s["recall_by_author"]["C/deepseek-v4-pro/generic"] == [12, 14]


def test_auto_labels_match_original_regexes(ref):
    study, ds, _ = ref
    orig = {(r["text_id"], r["trap"]): r["auto"]
            for r in csv.DictReader((ROOT / "results/labels_auto.csv").open(encoding="utf-8"))}
    new = {(r["text_id"], r["trap"]): r["auto"] for r in auto_writer_labels(study, ds)}
    assert new == orig


def test_auto_catches_match_original_regexes(ref):
    orig = {(r["audit_id"], r["trap"]): int(r["auto_caught"])
            for r in csv.DictReader((ROOT / "results/catches_review.csv").open(encoding="utf-8"))}
    new = {(r["audit_id"], r["trap"]): r["auto_caught"] for r in ref[2]["_review_rows"]}
    assert new == orig


def _legacy_constants():
    tree = ast.parse((ROOT / "src/run_experiment.py").read_text(encoding="utf-8"))
    return {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            for t in n.targets if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}


def test_prompts_identical_to_original(ref):
    study = ref[0]
    legacy = _legacy_constants()
    pr = study.prompts
    assert pr.system == legacy["SYSTEM"]
    assert pr.writer.replace("{source}", "{KART}") == legacy["WRITER"]
    assert pr.audit_same == legacy["AUDIT_SAME"]
    assert pr.audit_fresh.replace("{source}", "{KART}").replace("{text}", "{METIN}") == legacy["AUDIT_FRESH"]
    assert pr.typed == legacy["TYPED"]
    assert pr.format == legacy["FORMAT"]


def test_writer_messages_identical_to_stored(ref):
    study, ds, _ = ref
    for f in sorted((ROOT / "results/texts").glob("*.json")):
        t = json.loads(f.read_text(encoding="utf-8"))
        assert P.writer_messages(study.prompts, ds.cases[t["card"]].source) == t["messages"], f.name


def test_audit_messages_match_original_construction(ref):
    study, ds, _ = ref
    legacy = _legacy_constants()
    t = json.loads((ROOT / "results/texts/kart-03__openai-gpt-6-sol__r1.json").read_text(encoding="utf-8"))
    card = ds.cases["kart-03"].source
    tail = legacy["TYPED"] + "\n" + legacy["FORMAT"]
    a = P.audit_messages(study.prompts, "A", "typed", study.prompts.typed, card, t["metin"], t["messages"])
    assert a == t["messages"] + [{"role": "assistant", "content": t["metin"]},
                                 {"role": "user", "content": legacy["AUDIT_SAME"] + tail}]
    b = P.audit_messages(study.prompts, "C", "generic", study.prompts.typed, card, t["metin"], t["messages"])
    fresh = legacy["AUDIT_FRESH"].replace("{KART}", card).replace("{METIN}", t["metin"])
    assert b == [{"role": "system", "content": legacy["SYSTEM"]},
                 {"role": "user", "content": fresh + legacy["FORMAT"]}]


def test_audit_plan_matches_published_audits(ref):
    study, ds, _ = ref
    planned = {j.out.name for j in Runner(study, ds).plan_audit(assume_texts=True, include_existing=True)}
    # every planned audit already exists -> the plan is the published design, and a rerun is a no-op
    existing = {p.name for p in (ROOT / "results/audits").glob("*.json")}
    assert len(existing) == 384
    assert Runner(study, ds).plan_audit() == []
    assert planned == existing


def test_archived_study_refuses_to_run(capsys):
    assert main(["run", str(STUDY)]) == 2
    assert "archived" in capsys.readouterr().err
