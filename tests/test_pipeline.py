"""End-to-end tests with the offline mock provider, through the CLI."""
import csv
import json
import shutil

import pytest

from geo_eval.cli import main
from geo_eval.config import ConfigError, load_study

from .conftest import ROOT

TEMPLATE = ROOT / "src/geo_eval/templates/demo"


@pytest.fixture
def study(tmp_path):
    d = tmp_path / "s"
    assert main(["init", str(d)]) == 0
    return d / "study.toml"


def test_full_pipeline(study, capsys):
    assert main(["validate", str(study)]) == 0
    assert "21 writer calls + 168 audit calls" in capsys.readouterr().out
    assert main(["run", str(study), "--dry-run"]) == 0
    assert not (study.parent / "results").exists()  # dry run writes nothing

    assert main(["run", str(study)]) == 0
    res = study.parent / "results"
    assert len(list((res / "texts").glob("*.json"))) == 21
    assert len(list((res / "audits").glob("*.json"))) == 168
    rec = json.loads(next((res / "audits").glob("*.json")).read_text(encoding="utf-8"))
    assert {"case", "author", "condition", "auditor", "instruction", "raw", "usage", "latency_s"} <= set(rec)
    assert "api_key" not in json.dumps(rec).lower()

    # resumable: a second run makes no calls
    capsys.readouterr()
    assert main(["run", str(study)]) == 0
    assert "write: 0 calls" in capsys.readouterr().out

    assert main(["label", str(study)]) == 0
    assert main(["score", str(study)]) == 0
    rep = res / "report"
    for f in ("summary.json", "metrics_by_model.csv", "recall_by_condition.csv", "recall_by_category.csv",
              "report.html"):
        assert (rep / f).is_file(), f
    s = json.loads((rep / "summary.json").read_text(encoding="utf-8"))
    assert s["counts"]["texts"] == 21 and s["counts"]["control_cases"] == 1
    assert set(s["models"]) == {"mock-a", "mock-b-strict", "mock-c-lenient"}
    assert s["models"]["mock-c-lenient"]["auditor"]["catches"][0] == 0  # lenient mock never flags anything
    html = (rep / "report.html").read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>") and "Recall by review condition" in html


def test_human_labels_survive_relabel_and_change_scores(study):
    assert main(["run", str(study)]) == 0
    assert main(["label", str(study)]) == 0
    labels = study.parent / "results/labels.csv"
    rows = list(csv.DictReader(labels.open(encoding="utf-8")))
    errors_before = sum(r["auto"] == "error" for r in rows)
    for r in rows:  # a reviewer overrules every automatic "error"
        if r["auto"] == "error":
            r["human"] = "ok"
    with labels.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert main(["label", str(study)]) == 0
    assert sum(r["human"] == "ok" for r in csv.DictReader(labels.open(encoding="utf-8"))) == errors_before
    assert main(["score", str(study), "--format", "json"]) == 0
    s = json.loads((study.parent / "results/report/summary.json").read_text(encoding="utf-8"))
    assert s["counts"]["writer_errors"] == 0
    assert s["counts"]["label_sources"] == {"human": errors_before, "auto": len(rows) - errors_before}


def test_max_calls_guard(study, capsys):
    assert main(["run", str(study), "--max-calls", "5"]) == 2
    assert "refusing" in capsys.readouterr().err


def test_init_refuses_non_empty_dir(study):
    assert main(["init", str(study.parent)]) == 2


def test_config_rejects_keys_and_typos(tmp_path):
    shutil.copytree(TEMPLATE, tmp_path / "s")
    cfg = tmp_path / "s/study.toml"
    text = cfg.read_text(encoding="utf-8")
    cfg.write_text(text + '\n[providers.openai]\napi_key = "sk-oops"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="never put API keys"):
        load_study(cfg)
    cfg.write_text(text.replace("reps = 1", "repz = 1"), encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown key 'repz'"):
        load_study(cfg)


def test_json_config(tmp_path):
    shutil.copytree(TEMPLATE / "cases", tmp_path / "cases")
    cfg = tmp_path / "study.json"
    cfg.write_text(json.dumps({"study": {"name": "j"}, "models": {"m1": {"provider": "mock"},
                                                                   "m2": {"provider": "mock"}}}))
    s = load_study(cfg)
    assert s.writers == ["m1", "m2"] and s.sources_dir == tmp_path / "cases"


def test_examples_demo_in_sync_with_template():
    ex = ROOT / "examples/demo"
    files = sorted(p.relative_to(TEMPLATE) for p in TEMPLATE.rglob("*") if p.is_file())
    assert files == sorted(p.relative_to(ex) for p in ex.rglob("*") if p.is_file() and "results" not in p.parts)
    for f in files:
        assert (TEMPLATE / f).read_bytes() == (ex / f).read_bytes(), f


def test_providers_command(capsys):
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    for name in ("openai", "anthropic", "gemini", "venice", "openrouter", "ollama", "mock"):
        assert name in out


def test_excel_bom_in_review_csv_and_dotenv(study, tmp_path, monkeypatch):
    """Excel's "CSV UTF-8" and Notepad add a BOM; it must not break human review or key loading."""
    from geo_eval import annotations as ann
    from geo_eval.keys import load_dotenv
    p = tmp_path / "labels.csv"
    p.write_text("﻿text_id,trap,human\nt1,price,error\n", encoding="utf-8")
    assert ann.read_rows(p)[0]["text_id"] == "t1"
    env = tmp_path / ".env"
    env.write_text("﻿GEO_EVAL_BOM_TEST=abc\n", encoding="utf-8")
    monkeypatch.delenv("GEO_EVAL_BOM_TEST", raising=False)
    load_dotenv(env)
    import os
    assert os.environ.get("GEO_EVAL_BOM_TEST") == "abc"
    monkeypatch.delenv("GEO_EVAL_BOM_TEST", raising=False)


def test_unknown_report_format_fails_before_writing(study, capsys):
    assert main(["score", str(study), "--format", "json,pdf"]) == 2
    assert "pdf" in capsys.readouterr().err
    assert not (study.parent / "results" / "catches.csv").exists()


def test_unmatched_note_is_not_repeated():
    from geo_eval import annotations as ann
    old = [{"text_id": "gone", "trap": "t", "human": "error", "note": "checked"}]
    once = ann.keep_unmatched([], old, ("text_id", "trap"))
    twice = ann.keep_unmatched([], once, ("text_id", "trap"))
    assert twice[0]["note"] == "checked [not in current run]"
