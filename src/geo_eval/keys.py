"""API key handling: .env loading, lookup and redaction.

Keys are only ever read from environment variables (optionally populated from a
``.env`` file). They are never written to result files or logs.
"""
from __future__ import annotations

import os
import pathlib
import threading

_known: set[str] = set()
_lock = threading.Lock()


def load_dotenv(path: pathlib.Path) -> list[str]:
    """Load KEY=VALUE lines into os.environ without overriding existing values.

    Returns the names (not values) of the variables that were set.
    """
    if not path.is_file():
        return []
    loaded = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:]
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
            loaded.append(k)
    return loaded


def get_key(env_name: str | None) -> str | None:
    if not env_name:
        return None
    value = os.environ.get(env_name, "").strip()
    if not value or value in ("your-key-here", "changeme"):
        return None
    with _lock:
        _known.add(value)
    return value


def redact(text: str) -> str:
    """Replace any API key value seen by this process with '***'."""
    with _lock:
        known = list(_known)
    for k in known:
        if len(k) >= 6:
            text = text.replace(k, "***")
    return text
