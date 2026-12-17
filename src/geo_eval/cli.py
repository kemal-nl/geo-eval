"""Command-line interface: ``geo-eval <command> ...`` (or ``python -m geo_eval``)."""
from __future__ import annotations

import argparse
import logging
import pathlib
import shutil
import sys
from importlib import resources

from geo_eval import __version__
from geo_eval import annotations as ann
from geo_eval.config import ConfigError, Study, load_study
from geo_eval.dataset import Dataset, load_dataset
from geo_eval.keys import get_key, load_dotenv
from geo_eval.providers import PRESETS, ProviderError, resolve_settings
from geo_eval.reporting import FORMATS, write_reports
from geo_eval.runner import Runner
from geo_eval.scoring import auto_writer_labels, merge_labels, score

log = logging.getLogger("geo_eval")


def _load(config: str) -> tuple[Study, Dataset]:
    study = load_study(config)
    # .env next to the config, then in the working directory; real env vars always win
    for p in (study.root / ".env", pathlib.Path.cwd() / ".env"):
        names = load_dotenv(p)
        if names:
            log.debug("loaded %s from %s", ", ".join(names), p)
    return study, load_dataset(study)


def _key_status(study: Study) -> list[tuple[str, str, str]]:
    out = []
    for prov in sorted({m.provider for m in study.models.values()}):
        s = resolve_settings(prov, study.providers.get(prov))
        env = s.get("api_key_env")
        if s["type"] == "mock" or not env:
            out.append((prov, "-", "no key needed"))
        else:
            out.append((prov, env, "set" if get_key(env) else "MISSING"))
    return out


# -- commands --------------------------------------------------------------------------
def cmd_validate(args) -> int:
    study, ds = _load(args.config)
    runner = Runner(study, ds)
    n_w = len(ds.cases) * len(study.writers) * study.reps
    n_a = len(runner.plan_audit(assume_texts=True, include_existing=True))
    print(f"study      {study.name}")
    print(f"cases      {len(ds.cases)} ({sum(c.is_control for c in ds.cases.values())} control), "
          f"{sum(len(c.traps) for c in ds.cases.values())} traps")
    print(f"categories {', '.join(ds.categories()) or '-'}")
    print(f"models     {', '.join(f'{a} ({m.provider}:{m.model})' for a, m in study.models.items())}")
    print(f"planned    {n_w} writer calls + {n_a} audit calls (full run)")
    print(f"outputs    {study.output_dir}")
    ok = True
    for prov, env, status in _key_status(study):
        print(f"provider   {prov:12s} {env:22s} {status}")
        ok &= status != "MISSING"
    if study.archived:
        print("note       archived study: `run` will not add outputs without --force")
    print("OK" if ok else "config OK, but some API keys are missing")
    return 0 if ok or args.allow_missing_keys else 1


def cmd_run(args) -> int:
    study, ds = _load(args.config)
    if study.archived and not args.force and not args.dry_run:
        print(f"{study.name} is archived (its outputs are published data). Copy it and set archived = false, "
              f"or pass --force.", file=sys.stderr)
        return 2
    runner = Runner(study, ds)
    stages = ["write", "audit"] if args.stage == "all" else [args.stage]
    if args.dry_run:
        w = len(runner.plan_write()) if "write" in stages else 0
        total = _planned_calls(runner, stages)
        print(f"dry run: {w} writer calls, {total - w} audit calls would be made (existing outputs are skipped)")
        for line in runner.stale_outputs()[:5]:
            print(f"  ! stale: {line}")
        for prov, env, status in _key_status(study):
            print(f"  provider {prov}: {env} {status}")
        return 0
    stale = runner.stale_outputs()
    if stale and not args.force:
        print(f"{len(stale)} existing results do not match the current config, e.g.\n  " + "\n  ".join(stale[:5])
              + "\nResuming would mix them with new results. Use a new [outputs].dir, delete them, or pass --force."
              + "\nIf you delete them, move labels.csv and catches.csv aside too: their human decisions are keyed"
              + " by file name and would be applied to the new texts and audits.",
              file=sys.stderr)
        return 2
    if args.max_calls is not None:
        planned = _planned_calls(runner, stages)
        if planned > args.max_calls:
            print(f"refusing to run: up to {planned} API calls planned, --max-calls is {args.max_calls}",
                  file=sys.stderr)
            return 2
    failed = 0
    for stage in stages:
        jobs = runner.plan_write() if stage == "write" else runner.plan_audit()
        print(f"{stage}: {len(jobs)} calls to make")
        done, errors = runner.execute(jobs, args.workers)
        print(f"{stage}: {done} ok, {len(errors)} failed")
        for e in errors[:10]:
            print(f"  ! {e}", file=sys.stderr)
        failed += len(errors)
    if failed:
        print("some calls failed; rerun the same command to retry only the missing outputs", file=sys.stderr)
    return 1 if failed else 0


def _planned_calls(runner: Runner, stages: list[str]) -> int:
    """Calls a run would make: missing texts, plus missing audits of existing *and* to-be-written texts.

    Each call may be retried on transient errors; retries are not counted.
    """
    n = len(runner.plan_write()) if "write" in stages else 0
    if "audit" in stages:
        jobs = {j.out.name for j in runner.plan_audit()}
        if "write" in stages:
            jobs |= {j.out.name for j in runner.plan_audit(assume_texts=True)}
        n += len(jobs)
    return n


def _annotation_target(study: Study, path: pathlib.Path, archived_name: str) -> pathlib.Path:
    return study.report_dir / archived_name if study.archived else path


def cmd_label(args) -> int:
    study, ds = _load(args.config)
    existing = ann.read_labels(study.labels_file)
    rows = merge_labels(auto_writer_labels(study, ds), existing)
    if not rows:
        print("no texts with traps found; run `geo-eval run` first")
        return 1
    target = _annotation_target(study, study.labels_file, "labels_auto.csv")
    if not study.archived:
        rows = ann.keep_unmatched(rows, list(existing.values()), ("text_id", "trap"))
    ann.write_rows(target, rows, ann.LABEL_FIELDS)
    from collections import Counter
    c = Counter(r["auto"] for r in rows)
    reviewed = sum(1 for r in rows if r["human"])
    print(f"wrote {target}: {len(rows)} trap opportunities, auto labels {dict(c)}, {reviewed} human-reviewed")
    if c.get("check"):
        print("review the 'check' rows (and any others) by writing error/ok in the `human` column, then run "
              "`geo-eval score`")
    return 0


def cmd_score(args) -> int:
    formats = [f.strip() for f in args.format.split(",") if f.strip()]
    bad = [f for f in formats if f not in FORMATS]
    if bad or not formats:
        print(f"unknown report format(s) {', '.join(bad) or '(none)'}; choose from {', '.join(FORMATS)}",
              file=sys.stderr)
        return 2
    study, ds = _load(args.config)
    summary = score(study, ds)
    if not summary["counts"]["texts"]:
        print(f"no results in {study.output_dir}; run `geo-eval run` first", file=sys.stderr)
        return 1
    target = _annotation_target(study, study.catches_file, "catches_review.csv")
    rows = summary["_review_rows"]
    old = ann.read_rows(study.catches_file)
    notes = {(r.get("audit_id"), r.get("trap")): r.get("note", "") for r in old if r.get("note")}
    for r in rows:
        r["note"] = notes.get((r["audit_id"], r["trap"]), "")
    if not study.archived:
        rows = ann.keep_unmatched(rows, old, ("audit_id", "trap"))
    if rows:
        ann.write_rows(target, rows, ann.CATCH_FIELDS)
    out = pathlib.Path(args.out).resolve() if args.out else study.report_dir
    written = write_reports(summary, out, formats, study.description)
    c = summary["counts"]
    print(f"{study.name}: {c['texts']} texts, {c['audits']} audits, {c['writer_errors']} writer errors "
          f"in {c['trap_opportunities']} trap opportunities")
    print("recall (caught/total):")
    for k, v in summary["recall"].items():
        print(f"  {k:12s} {v[0]:>4}/{v[1]:<4} {100 * v[0] / v[1]:5.1f}%")
    if summary["_review_rows"]:
        print(f"catch review file: {target}")
    for p in written:
        print(f"wrote {p}")
    return 0


def cmd_providers(args) -> int:
    print(f"{'preset':12s} {'type':18s} {'key variable':22s} status")
    for name, s in PRESETS.items():
        env = s.get("api_key_env")
        status = "no key needed" if not env else ("set" if get_key(env) else "not set")
        print(f"{name:12s} {s['type']:18s} {env or '-':22s} {status}")
    print("\nAny OpenAI-compatible endpoint: add [providers.<name>] with type = \"openai_compatible\", base_url and "
          "api_key_env to your study config.")
    return 0


def _copy_template(dest: pathlib.Path) -> None:
    if dest.exists() and any(dest.iterdir()):
        raise ConfigError(f"{dest} exists and is not empty")
    src = resources.files("geo_eval") / "templates" / "demo"
    with resources.as_file(src) as s:
        shutil.copytree(s, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))


def cmd_init(args) -> int:
    dest = pathlib.Path(args.directory).resolve()
    _copy_template(dest)
    print(f"created {dest}\n\nnext steps:\n  geo-eval validate {dest / 'study.toml'}\n"
          f"  geo-eval run {dest / 'study.toml'}        # mock models: offline, no API key\n"
          f"  geo-eval label {dest / 'study.toml'}\n  geo-eval score {dest / 'study.toml'}\n\n"
          f"Then replace cases/ with your own data and the mock models with real ones (see the comments in "
          f"study.toml).")
    return 0


def cmd_demo(args) -> int:
    dest = pathlib.Path(args.directory).resolve()
    _copy_template(dest)
    cfg = str(dest / "study.toml")
    print(f"demo study copied to {dest} (mock models, no network)")
    rc = cmd_run(argparse.Namespace(config=cfg, stage="all", dry_run=False, workers=None, max_calls=None,
                                    force=False))
    rc = rc or cmd_label(argparse.Namespace(config=cfg))
    rc = rc or cmd_score(argparse.Namespace(config=cfg, format=",".join(FORMATS), out=None))
    if rc == 0:
        print(f"\nopen {dest / 'results' / 'report' / 'report.html'}\n"
              "Note: mock models are mechanical; these numbers only show that the pipeline works.")
    return rc


# -- entry point -------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="geo-eval", description="Measure who catches an LLM's mistakes: "
                                "same-session, fresh-session and cross-model review.")
    p.add_argument("--version", action="version", version=f"geo-eval {__version__}")
    p.add_argument("-v", "--verbose", action="count", default=0, help="more logging (-vv for debug)")
    p.add_argument("--log-file", help="also write logs to this file")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create a new study from the demo template")
    s.add_argument("directory")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("demo", help="copy the demo study and run the full pipeline with mock models")
    s.add_argument("directory", nargs="?", default="geo-eval-demo")
    s.set_defaults(func=cmd_demo)

    s = sub.add_parser("validate", help="check a study config, dataset and API keys")
    s.add_argument("config")
    s.add_argument("--allow-missing-keys", action="store_true", help="exit 0 even if keys are missing")
    s.set_defaults(func=cmd_validate)

    s = sub.add_parser("run", help="generate texts and audits (resumable)")
    s.add_argument("config")
    s.add_argument("--stage", choices=["write", "audit", "all"], default="all")
    s.add_argument("--dry-run", action="store_true", help="show how many calls would be made; call nothing")
    s.add_argument("--workers", type=int, help="parallel requests (default: config)")
    s.add_argument("--max-calls", type=int, help="refuse to start if more calls than this are planned")
    s.add_argument("--force", action="store_true",
                   help="run an archived study, or resume although existing results no longer match "
                        "the config (old and new results are then mixed)")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("label", help="propose writer-error labels for human review")
    s.add_argument("config")
    s.set_defaults(func=cmd_label)

    for name in ("score", "report"):
        s = sub.add_parser(name, help="score audits and write reports" if name == "score" else "alias of score")
        s.add_argument("config")
        s.add_argument("--format", default=",".join(FORMATS), help="comma-separated: json,csv,html")
        s.add_argument("--out", help="report directory (default: [outputs].report_dir)")
        s.set_defaults(func=cmd_score)

    s = sub.add_parser("providers", help="list built-in provider presets and key status")
    s.set_defaults(func=cmd_providers)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    level = logging.WARNING - 10 * min(args.verbose, 2)
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if args.log_file:
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers,
                        force=True)
    try:
        return args.func(args)
    except (ConfigError, ProviderError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted; rerun the same command to resume", file=sys.stderr)
        return 130
