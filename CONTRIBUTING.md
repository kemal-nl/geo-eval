# Contributing to geo-eval

Thanks for your interest! Bug reports, providers, datasets, categories, docs and analysis ideas are all welcome.

## Development setup

```bash
git clone https://github.com/kemal-nl/geo-eval.git
cd geo-eval
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                 # offline, takes a few seconds, no API keys needed
ruff check src tests
geo-eval demo /tmp/demo
```

## Ground rules

- **Never commit keys or private data.** `.env` is git-ignored, and `tests/test_no_secrets.py` scans tracked files for common key formats. Use the `mock` provider or the `FakeAPI` server in `tests/test_providers.py` for tests. Tests must never call a real API.
- **Do not change the reference study's data.** That means `data/`, `results/texts`, `results/audits`, the hand-labelled CSVs, `report/` and `prompts/`. They are published research data. `tests/test_reference_study.py` must keep passing. If a change in scoring logic changes those numbers, that is a bug unless it is discussed in an issue first.
- **Keep the runtime dependency-free.** New runtime dependencies need a strong reason. Dev-only tools are fine.
- **Do not overstate.** Docs and reports must not claim results, users or provider support that have not been verified. Mark untested paths as such.

## Making a change

1. Open an issue for anything beyond a small fix, so we can agree on the approach.
2. Create a branch, make the change and add tests.
3. Update the docs and the `Unreleased` section of `CHANGELOG.md` for user-facing changes.
4. Open a pull request. The template has a short checklist.

## Common contributions

- **A provider.** If the provider is OpenAI-compatible, a config entry may be enough; consider documenting it in `docs/providers.md`. Otherwise see "Adding a provider type" in that file.
- **A dataset or study.** Follow [docs/dataset-format.md](docs/dataset-format.md). Use synthetic or properly licensed data, include a control case, and write `error_if`/`ok_if` before running models. If you publish results, include the hand-reviewed label files.
- **A category.** Add it to `geo_eval/categories.py` with a description and a typed-instruction hint, together with an example case in the demo template (keep `examples/demo` in sync, which a test checks).

## Style

- Python 3.10+, type hints where they help, `ruff check` clean, 120-character lines.
- Small, readable modules. Prefer clarity to cleverness.
- Commit messages: imperative mood ("Add Gemini retry test").

## Releases

Maintainers follow [docs/releasing.md](docs/releasing.md).

By contributing you agree that your contributions are licensed under the MIT License, and you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
