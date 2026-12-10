"""Small memory between checks (grace counters, restart count, DeepSeek day start, recent events), kept in a
state file written atomically. One lock: the collector thread and the UI thread both touch it."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from egbar.config import app_dir

STATE_VERSION = 1


class State:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or app_dir() / "state.json"
        self.lock = threading.RLock()
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": STATE_VERSION}
        if not isinstance(raw, dict) or raw.get("version") != STATE_VERSION:
            return {"version": STATE_VERSION}
        return raw

    def get(self, key: str, default: Any = None) -> Any:
        with self.lock:
            return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        with self.lock:
            self.data[key] = value

    def save(self) -> None:
        with self.lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(self.data), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass  # state is a convenience; losing it only resets counters
