# Releasing

geo-eval uses [Semantic Versioning](https://semver.org/). The version lives in `src/geo_eval/__init__.py` (`__version__`). `pyproject.toml` reads it from there.

## Checklist

1. `main` is green in CI.
2. **Live check (maintainer, with your own keys; costs a few cents).** In a scratch directory:
   ```bash
   geo-eval init /tmp/live && cd /tmp/live
   # replace the mock models with one cheap model per provider you want to verify, and keep the run small:
   #   [experiment] conditions = ["A", "C"], instructions = ["generic"], reps = 1
   # (2 models x 7 cases = 14 texts + 14 x 2 audits = 42 calls)
   geo-eval run study.toml --dry-run
   geo-eval run study.toml --max-calls 50
   geo-eval label study.toml && geo-eval score study.toml
   ```
   Note in the release notes which providers were verified live.
3. Move the `Unreleased` entries in `CHANGELOG.md` under the new version and date, and update the compare links at the bottom.
4. Bump `__version__`.
5. Commit (`Release vX.Y.Z`), tag and push:
   ```bash
   git tag -a vX.Y.Z -m "geo-eval X.Y.Z"
   git push origin main vX.Y.Z
   ```
6. The `Release` workflow checks that the tag matches `__version__`, runs the tests, builds the sdist and wheel, and creates a GitHub release whose notes are the CHANGELOG section.
7. **PyPI (optional, one-time setup).** Configure a [trusted publisher](https://docs.pypi.org/trusted-publishers/) on PyPI for this repository, workflow `release.yml` and environment `pypi`. Create the `pypi` environment in the GitHub settings and set the repository variable `PUBLISH_TO_PYPI=true`. Until then the PyPI job is skipped.
