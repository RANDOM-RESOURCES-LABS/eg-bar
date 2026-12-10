"""Claude plan use (5-hour and weekly %) from ~/.claude/usage-cache.json, written by the Claude Code status line."""

from __future__ import annotations

import json
import time

from egbar.config import home
from egbar.model import SourceResult
from egbar.sources import Context, obj


def check(ctx: Context) -> SourceResult:
    p = home() / ".claude" / "usage-cache.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SourceResult("claude_plan", ok=True, data={"plan": {}, "age": None})
    except (OSError, ValueError):
        return SourceResult.fail("claude_plan", "the Claude usage file could not be read")
    if not isinstance(d, dict):
        return SourceResult.fail("claude_plan", "the Claude usage file holds something unexpected")
    plan: dict[str, int] = {}
    limits = obj(d.get("rate_limits"))
    for k in ("five_hour", "seven_day"):
        v = obj(limits.get(k))
        pct = v.get("used_percentage")
        if isinstance(pct, int | float) and not isinstance(pct, bool) and 0 <= pct <= 1000:
            plan[k] = round(pct)
    ts = d.get("ts")
    age = time.time() - ts if isinstance(ts, int | float) and not isinstance(ts, bool) else None
    return SourceResult("claude_plan", ok=True, data={"plan": plan, "age": age})
