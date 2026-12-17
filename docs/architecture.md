# Architecture

```
geo_eval/
  cli.py            argparse entry point: init, demo, validate, run, label, score/report, providers
  config.py         Study dataclass; TOML/JSON loading; validation (unknown keys, models, prompts, no keys)
  dataset.py        Case/Trap loading from sources + facts (+ optional rules file); rule validation
  categories.py     built-in categories, type -> category aliases, typed-instruction builder
  prompts.py        default prompts; single-pass rendering; writer and A/B/C audit message assembly
  runner.py         job planning (resumable), thread pool execution, result files
  rules.py          declarative regex rules and classifiers
  annotations.py    labels.csv / catches.csv reading and writing (human columns are preserved)
  scoring.py        audit parsing, labels, catches, recall tables, flags, per-model metrics
  reporting.py      summary.json, CSV tables, self-contained report.html
  keys.py           .env loading, key lookup, redaction
  providers/
    base.py         Provider base: retries, backoff, Retry-After, rate limiter, HTTP + error mapping
    openai_compat.py, anthropic.py, gemini.py, mock.py
  templates/demo/   the study copied by `geo-eval init` / `geo-eval demo`
```

## Data flow

1. `load_study` → `Study`; `load_dataset` → `Dataset` (cases, traps, flags).
2. `Runner.plan_write` / `plan_audit` build one `Job` per missing output file. `execute` runs them in a thread pool, and each job writes one JSON file atomically.
3. `scoring.auto_writer_labels` applies `writer_rule` to each text. `score` merges human labels, parses audits, applies `catch_rule` and human catch decisions, and aggregates the results.
4. `reporting.write_reports` writes JSON, CSV and HTML.

## Result files

`texts/<case>__<writer>__r<rep>.json`:

```json
{"case": "...", "author": "<alias>", "rep": 1, "messages": [...], "text": "...",
 "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "provider": "...", "model": "...",
 "latency_s": 1.23, "created_at": "2026-12-14T10:00:00+00:00"}
```

`audits/<text-id>__<condition>__<auditor>__<instruction>.json`:

```json
{"case": "...", "author": "...", "rep": 1, "condition": "A", "auditor": "...", "instruction": "generic",
 "raw": "<model output>", "usage": {...}, "provider": "...", "model": "...", "latency_s": 2.5, "created_at": "..."}
```

Files written by the original scripts use `card` and `metin` instead of `case` and `text`, and have no latency fields. The reader accepts both.

## Design choices

- **No runtime dependencies.** HTTP, JSON, CSV, TOML (3.11+), threads and HTML all come from the standard library. Installation is fast and the supply-chain surface is small.
- **One file per call.** This makes runs resumable, easy to inspect and diff, and means a crash loses at most the calls that were in flight.
- **Humans in the loop.** Regex rules only propose labels. Human columns always win, and they are never overwritten.
- **The reference study is a test fixture.** `tests/test_reference_study.py` asserts that the framework reproduces the published numbers, prompts and audit plan exactly.
