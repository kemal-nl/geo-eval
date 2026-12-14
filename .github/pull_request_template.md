## What does this change?

<!-- One or two sentences. Link the issue if there is one: Fixes #123 -->

## Type

- [ ] Bug fix
- [ ] New feature (provider, category, report, CLI)
- [ ] Dataset / study
- [ ] Documentation
- [ ] Maintenance

## Checklist

- [ ] `pytest` passes locally (no API keys needed)
- [ ] `ruff check src tests` passes
- [ ] New behaviour has tests (use the mock provider or the fake HTTP server in `tests/test_providers.py`)
- [ ] Docs / CHANGELOG (`Unreleased`) updated if user-facing
- [ ] No API keys, `.env` files or private data are included
- [ ] The published reference results (`results/`, `data/`) are unchanged, or the change is explained below

## Notes for reviewers
