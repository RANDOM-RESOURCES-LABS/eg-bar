"""The proxy's usage log on this computer (~/.litellm/usage.jsonl). The server's copy arrives with the home server
probe; the rules join both. A row: ts, alias, model, provider, ok, in, out, error, ms, rl_req, rl_tok, cache."""

from __future__ import annotations

import json
from typing import Any

from egbar.config import home
from egbar.model import SourceResult
from egbar.sources import Context


def parse_rows(text: str) -> list[dict[str, Any]]:
    """Keep only well-formed rows (a dict with a numeric ts); a bad line is skipped, never fatal."""
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        ts = r.get("ts")
        if isinstance(ts, bool) or not isinstance(ts, int | float):
            continue
        for k in ("in", "out", "ms", "rl_req", "rl_tok"):
            v = r.get(k)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int | float)):
                r[k] = None
        rows.append(r)
    return rows


def local_log_path():
    return home() / ".litellm" / "usage.jsonl"


def check(ctx: Context) -> SourceResult:
    p = local_log_path()
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return SourceResult("usage_log", ok=True, data={"rows": [], "present": False})
    except OSError:
        return SourceResult.fail("usage_log", f"{p} could not be read", rows=[])
    return SourceResult("usage_log", ok=True, data={"rows": parse_rows(text), "present": True})
