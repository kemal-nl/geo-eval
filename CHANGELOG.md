# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

**What the version number covers:** the CLI commands and flags, the study config schema, the dataset/rules format, the result-file format and the `summary.json` keys. Breaking any of these requires a new major version. Internal Python modules are not a stable API yet.

## [Unreleased]

## [1.0.0] - 2026-12-14

The research scripts become an installable, general-purpose framework. The reference study's data and results are unchanged.

### Added

- `geo_eval` Python package with a `geo-eval` CLI: `init`, `demo`, `validate`, `run` (with `--dry-run` and `--max-calls`), `label`, `score`/`report`, `providers`.
- Study configs in TOML or JSON: models, providers, conditions (A/B/C), instructions (generic/typed), repetitions, temperatures, prompts with variables, and the output JSON schema in any language.
- Provider adapters: OpenAI, Anthropic, Google Gemini, any OpenAI-compatible endpoint (presets for Venice, OpenRouter and Ollama), and an offline deterministic `mock` provider.
- Reliability: exponential backoff with jitter, `Retry-After` support (capped at `backoff_max`), retries on empty responses and on connections dropped mid-response, fail-fast on auth and validation errors, per-provider rate limiting, atomic result files, resumable runs.
- Empty responses caused by the token limit, a content filter or a blocked prompt (OpenAI `finish_reason`, Anthropic `stop_reason`, Gemini `finishReason`/`blockReason`) fail at once with a hint, instead of being retried and billed again.
- CSV review files, `.env` files and configs saved with a UTF-8 BOM (Excel, Notepad) are read correctly.
- Key handling: keys only from environment variables or `.env`; configs containing keys (including in headers or URLs) are rejected; keys are redacted from errors and logs before any truncation; HTTP redirects are refused so keys are never sent to another host.
- Data safety: `run` refuses to resume over texts written with different prompts or model ids; `score` counts only records that belong to the current config; human decisions in `labels.csv`/`catches.csv` are never dropped; CSV files are written atomically and model text in them is neutralised against spreadsheet formula injection.
- Audit parsing: tolerant `lenient` parser by default; `strict` reproduces the reference study's original parser. Audit files now also store the exact prompt messages.
- Dataset format with declarative regex rules (`writer_rule`, `catch_rule`), control cases, custom audit flags, and an optional separate rules file.
- Evaluation categories: hallucination, misinformation, prompt injection, sensitive information leak, price inconsistency, source accuracy (custom categories are also supported).
- Metrics: recall by condition, instruction, category, auditor and writer; writer error rate; false alarms on control cases; revise-verdict rate; parse failures; tokens, cost (when prices are configured) and latency per model.
- Reports: `summary.json`, CSV tables and a self-contained HTML report.
- Demo study (7 synthetic cases, one per category plus a control) and `examples/`, including an OpenAI-only config.
- The reference study described as a framework study (`studies/kuzeyhat/`), with its regex rules in declarative form. The framework report of the published data is in `results/report/`.
- Offline test suite (no API keys), including a regression test that the framework reproduces the published reference results, prompts and audit plan exactly.
- Open-source project files: MIT license, contributing guide, code of conduct, security policy, issue and PR templates, CI (lint; tests on Python 3.10–3.14 on Linux and 3.10/3.14 on macOS and Windows; build and wheel smoke test), release workflow, Dependabot.
- English documentation: methodology, configuration, providers, dataset format, architecture, releasing.

### Unchanged

- Reference study data: `data/`, `prompts/`, `report/`, `results/texts`, `results/audits`, the hand-labelled CSVs, `results/summary.json` and the figures.
- The original scripts in `src/*.py` still work as before.

## [0.1.0] - 2026-11-13

Research release (git commit `9f3263e`): the original experiment scripts, data, 384 audits, hand labels and report.

[Unreleased]: https://github.com/kemal-nl/geo-eval/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/kemal-nl/geo-eval/releases/tag/v1.0.0
[0.1.0]: https://github.com/kemal-nl/geo-eval/commit/9f3263e
