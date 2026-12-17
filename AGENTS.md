# Instructions for coding agents

These rules apply to any coding agent (Codex, Claude Code, others) working in this repository. They repeat the parts of [CONTRIBUTING.md](CONTRIBUTING.md) that an agent is most likely to break.

## Setup and checks

```bash
pip install -e ".[dev]"
ruff check src tests
pytest                      # offline, a few seconds, no API keys
geo-eval demo /tmp/demo     # end-to-end smoke test with mock models
```

Run all three before you say a change is done. Report failures as they are; do not describe a test as passing unless you ran it.

## Hard rules

- **Never call a real model API** from tests or while checking a change. Use the `mock` provider or the `FakeAPI` server in `tests/test_providers.py`.
- **Never commit keys.** Keys come only from environment variables or `.env` (git-ignored). `tests/test_no_secrets.py` scans tracked files.
- **Do not edit the reference study's data:** `data/`, `prompts/`, `report/`, `results/texts/`, `results/audits/`, `results/summary.json`, the hand-labelled CSVs in `results/` and the figures. `tests/test_reference_study.py` must keep passing. If a scoring change moves those numbers, stop and explain why instead of updating the expected values.
- **Leave the original scripts alone:** `src/run_experiment.py`, `src/autocheck.py`, `src/score_audits.py`, `src/figures.py`, `src/smoke_test.py`.
- **No new runtime dependencies.** The package uses only the standard library (plus `tomli` on Python 3.10). Dev-only tools are fine.
- **Do not overstate.** Docs must not claim results, users or verified provider support that do not exist.

## Layout

- `src/geo_eval/`: the package. `providers/` (HTTP adapters), `runner.py` (write and audit calls), `scoring.py`, `reporting.py`, `cli.py`.
- `tests/`: offline test suite.
- `studies/kuzeyhat/`: the reference study config. It is archived: `run` will not add calls to it.
- `examples/`: demo and provider example configs.

## Style

Python 3.10+, 120-character lines, `ruff check` clean, small readable functions. User-facing changes go in the `Unreleased` section of `CHANGELOG.md`.
