"""Guard against committing API keys or .env files."""
import re
import subprocess

import pytest

from .conftest import ROOT

KEY_PATTERNS = [
    r"sk-[A-Za-z0-9_-]{20,}",          # OpenAI-style
    r"sk-ant-[A-Za-z0-9_-]{20,}",      # Anthropic
    r"AIza[0-9A-Za-z_-]{35}",          # Google
    r"sk-or-v1-[0-9a-f]{20,}",         # OpenRouter
    r"ghp_[A-Za-z0-9]{36}",            # GitHub token
    r"(?i)(api[_-]?key|secret|token)\s*=\s*['\"][A-Za-z0-9_\-]{24,}['\"]",
]


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [ROOT / p for p in out.decode().split("\0") if p]


def test_no_env_files_tracked():
    names = {p.name for p in tracked_files()}
    assert ".env" not in names
    assert not any(n.startswith(".env.") and n != ".env.example" for n in names)


def test_no_api_keys_in_tracked_files():
    hits = []
    for p in tracked_files():
        if p.suffix in (".png", ".jpg", ".pdf") or not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in KEY_PATTERNS:
            for m in re.finditer(pat, text):
                hits.append(f"{p.relative_to(ROOT)}: {m.group(0)[:12]}...")
    assert not hits, hits


def test_gitignore_covers_env():
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert re.search(r"^\.env$", gi, re.M)
