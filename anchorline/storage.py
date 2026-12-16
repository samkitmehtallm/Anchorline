"""Tiny JSON-file state store.

Every collection lives in its own file under ``data/``. Reads and writes are
whole-file (these are small, low-frequency collections — at most a few
hundred trades over a one-week pilot) which keeps the format trivially
readable by both the dashboard (static JSON fetch) and a human reviewer.
"""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any

from anchorline import config

_FILES = {
    "trades": "trades.json",
    "news_seen": "news_seen.json",
    "decisions": "decisions.json",
    "sources": "sources.json",
    "rules": "rules.json",
    "rule_changes": "rule_changes.json",
    "emails": "emails.json",
    "equity": "equity.json",
    "families": "families.json",
    "runs": "runs.json",
    "costs": "costs.json",
}

_DEFAULTS: dict[str, Any] = {
    "trades": [],
    "news_seen": [],
    "decisions": [],
    "sources": [],
    "rules": {},
    "rule_changes": [],
    "emails": [],
    "equity": [],
    "families": [],
    "runs": [],
    "costs": [],
}


def _path(name: str) -> str:
    return os.path.join(config.SETTINGS.state_dir, _FILES[name])


def load(name: str) -> Any:
    path = _path(name)
    if not os.path.exists(path):
        return json.loads(json.dumps(_DEFAULTS[name]))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(name: str, data: Any) -> None:
    """Atomic write: write to a temp file in the same directory, then rename."""
    path = _path(name)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=False, default=str)
            fh.write("\n")
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def append(name: str, item: Any) -> None:
    data = load(name)
    data.append(item)
    save(name, data)


def all_files() -> list[str]:
    return [_path(name) for name in _FILES]
