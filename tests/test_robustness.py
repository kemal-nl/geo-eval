"""Edge cases found in review: parsing, annotations, config validation, stale outputs."""
import csv
import json
import shutil

import pytest

from geo_eval import annotations as ann
from geo_eval.cli import main
from geo_eval.config import ConfigError, OutputSchema, load_study
from geo_eval.dataset import load_dataset
from geo_eval.scoring import parse_audit, score

from .conftest import ROOT

TEMPLATE = ROOT / "src/geo_eval/templates/demo"
EN = OutputSchema()


@pytest.mark.parametrize("raw,n", [
    ('{"issues": [{"quote": "a", "problem": "b"}], "verdict": "revise"}', 1),
    ('{"verdict": "revise", "issues": [{"quote": "a", "problem": "b"}]}', 1),      # key order
    ('```json\n{"issues": [], "verdict": "needs work"}\n```', 0),                  # multi-word verdict
    ('draft {"issues": [1]} final {"issues": [{"quote": "x"}, {"quote": "y"}]}', 2),  # last object wins
    ('{"issues": [{"quote": "a"}], " verdict": "revise"}', 1),                     # stray space in key
])
def test_lenient_parser(raw, n):
    assert len(parse_audit(raw, EN)["issues"]) == n


@pytest.mark.parametrize("raw", ['{"issues": 1, "verdict": "revise"}', '{"issues": "abc"}', "no json", ""])
def test_invalid_structures_are_parse_failures(raw):
    assert parse_audit(raw, EN) is None


def test_reference_sensitivity_to_parser():
    """Documented in README: 2 strict-parser failures hide 2 correct catches in condition C."""
    study = load_study(ROOT / "studies/kuzeyhat/study.toml")
    ds = load_dataset(study)
    study.schema.parse_mode = "lenient"
    study.catches_file = study.report_dir / "does-not-exist.csv"   # use the regex proposals only
    rec = score(study, ds)["recall"]
    assert rec["C/generic"] == [16, 26] and rec["C/typed"] == [20, 26]
    assert rec["A/generic"] == [4, 13] and rec["B/typed"] == [8, 13]


def test_csv_formula_neutralised(tmp_path):
    p = tmp_path / "c.csv"
    ann.write_rows(p, [{"audit_id": "a", "trap": "t", "evidence": "=HYPERLINK(\"x\")", "human": ""}], ann.CATCH_FIELDS)
    row = next(csv.DictReader(p.open(encoding="utf-8")))
    assert row["evidence"].startswith("'=")


def test_invalid_human_values_are_rejected(tmp_path):
    p = tmp_path / "l.csv"
    ann.write_rows(p, [{"text_id": "t", "trap": "x", "auto": "ok", "human": "erro"}], ann.LABEL_FIELDS)
    with pytest.raises(ConfigError, match="erro"):
        ann.read_labels(p)
    ann.write_rows(p, [{"text_id": "t", "trap": "x", "auto": "ok", "human": "Error"}], ann.LABEL_FIELDS)
    assert ann.read_labels(p)[("t", "x")]["human"] == "error"


@pytest.fixture
def study(tmp_path):
    shutil.copytree(TEMPLATE, tmp_path / "s")
    return tmp_path / "s/study.toml"


def test_human_decisions_kept_when_rows_disappear(study):
    assert main(["run", str(study)]) == 0
    assert main(["label", str(study)]) == 0
    labels = study.parent / "results/labels.csv"
    rows = list(csv.DictReader(labels.open(encoding="utf-8")))
    rows.append({**rows[0], "text_id": "gone__mock-a__r9", "human": "error"})
    ann.write_rows(labels, rows, ann.LABEL_FIELDS)
    assert main(["label", str(study)]) == 0
    kept = [r for r in csv.DictReader(labels.open(encoding="utf-8")) if r["text_id"] == "gone__mock-a__r9"]
    assert kept and kept[0]["human"] == "error" and "not in current run" in kept[0]["note"]


def test_stale_outputs_block_resume(study, capsys):
    assert main(["run", str(study), "--stage", "write"]) == 0
    cfg = study.read_text(encoding="utf-8")
    study.write_text(cfg.replace('date = "1 December 2026"', 'date = "2 December 2026"'), encoding="utf-8")
    assert main(["run", str(study)]) == 2
    assert "do not match the current config" in capsys.readouterr().err


def test_reducing_reps_scores_only_current_records(study, capsys):
    cfg = study.read_text(encoding="utf-8")
    study.write_text(cfg.replace("reps = 1", "reps = 2"), encoding="utf-8")
    assert main(["run", str(study)]) == 0
    study.write_text(cfg, encoding="utf-8")
    capsys.readouterr()
    assert main(["run", str(study), "--dry-run"]) == 0
    assert "0 audit calls" in capsys.readouterr().out
    assert main(["score", str(study), "--format", "json"]) == 0
    s = json.loads((study.parent / "results/report/summary.json").read_text(encoding="utf-8"))
    assert s["counts"]["texts"] == 21 and s["counts"]["records_ignored_out_of_scope"] == 168


def test_score_without_results_fails_clearly(study, capsys):
    assert main(["score", str(study)]) == 1
    assert "run `geo-eval run` first" in capsys.readouterr().err


@pytest.mark.parametrize("extra,msg", [
    ('[providers.openai]\nheaders = { Authorization = "Bearer x" }\n', "looks like a credential"),
    ('[providers.custom]\ntype = "openai_compatible"\nbase_url = "https://u:p@host/v1"\n', "contains credentials"),
    ('[providers.openai]\nbase_urll = "x"\n', "unknown key 'base_urll'"),
    ('[models.Mock-A]\nprovider = "mock"\n', "differ only by case"),
])
def test_config_rejects(study, extra, msg):
    study.write_text(study.read_text(encoding="utf-8") + "\n" + extra, encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load_study(study)


def test_duplicate_writers_rejected(study):
    cfg = study.read_text(encoding="utf-8")
    study.write_text(cfg.replace('writers = ["mock-a",', 'writers = ["mock-a", "mock-a",'), encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicates"):
        load_study(study)


def test_facts_without_traps_list_rejected(study):
    (study.parent / "cases/control-01.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ConfigError, match="traps"):
        load_dataset(load_study(study))


def test_nested_audit_object_is_found():
    assert parse_audit('{"result": {"issues": [{"quote": "a"}], "verdict": "revise"}}', EN)["issues"]


def test_changed_audit_prompt_blocks_resume(study, capsys):
    assert main(["run", str(study)]) == 0
    cfg = study.read_text(encoding="utf-8")
    study.write_text(cfg + '\n[prompts]\naudit_same = "Check it again.\\n"\n', encoding="utf-8")
    assert main(["run", str(study)]) == 2
    assert "audited with a different prompt" in capsys.readouterr().err


def test_duplicate_catch_decisions_rejected(tmp_path):
    p = tmp_path / "c.csv"
    row = {"audit_id": "a", "trap": "t", "human": "1"}
    ann.write_rows(p, [row, {**row, "human": "0"}], ann.CATCH_FIELDS)
    with pytest.raises(ConfigError, match="duplicate"):
        ann.read_catch_decisions(p)
