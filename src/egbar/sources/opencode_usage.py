"""OpenCode use today: `opencode stats --days 0 --json`. Cost is money, so it is read as an exact Decimal."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from egbar import harnesses, procs
from egbar.model import SourceResult
from egbar.sources import Context, arr, obj


def _int(v: Any) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def _cost(v: Any) -> Decimal | None:
    if isinstance(v, Decimal) and v.is_finite() and v >= 0:
        return v
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return Decimal(v)
    return None


def parse(text: str) -> dict[str, Any]:
    d = json.loads(text, parse_float=Decimal)
    if not isinstance(d, dict):
        raise ValueError("not an object")
    tok = obj(d.get("tokens"))
    cache = obj(tok.get("cache"))
    models = []
    for m in arr(d.get("models")):
        if not isinstance(m, dict):
            continue
        mm = obj(m.get("model"))
        mt = obj(m.get("tokens"))
        models.append(
            {
                "id": str(mm.get("id") or "unknown"),
                "steps": _int(m.get("steps")),
                "tokens": _int(mt.get("input")) + _int(mt.get("output")),
                "cost": _cost(m.get("cost")),
            }
        )
    models.sort(key=lambda m: -m["steps"])
    return {
        "sessions": _int(d.get("sessions")),
        "prompts": _int(d.get("prompts")),
        "in": _int(tok.get("input")),
        "out": _int(tok.get("output")),
        "cache_read": _int(cache.get("read")),
        "cost": _cost(d.get("cost")),
        "models": models,
    }


def check(ctx: Context) -> SourceResult:
    exe = harnesses.opencode_cli()
    if not exe:
        return SourceResult("opencode_usage", ok=True, data={"installed": False})
    try:
        r = procs.run([exe, "stats", "--days", "0", "--json"], timeout=20)
    except procs.ToolMissing:
        return SourceResult("opencode_usage", ok=True, data={"installed": False})
    except procs.ToolTimeout:
        return SourceResult.fail("opencode_usage", "OpenCode stats took longer than 20 s")
    if r.code != 0:
        return SourceResult.fail("opencode_usage", "OpenCode stats failed")
    try:
        data = parse(r.out)
    except ValueError:
        return SourceResult.fail("opencode_usage", "OpenCode stats gave unreadable output")
    return SourceResult("opencode_usage", ok=True, data={"installed": True, **data})
