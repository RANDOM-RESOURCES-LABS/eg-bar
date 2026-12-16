"""OpenCode: its background service and sessions, through the opencode CLI (the service API needs its own auth,
which `opencode api` handles)."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from egbar import harnesses, procs
from egbar.model import SourceResult
from egbar.sources import Context, arr, obj

URL = re.compile(r"https?://[\w.\-\[\]:]+(?:/\S*)?")


def _api(exe: str, path: str, timeout: float) -> Any:
    r = procs.run([exe, "api", "GET", path], timeout=timeout)
    if r.code != 0:
        raise ValueError(path)
    return json.loads(r.out).get("data")


def _last_active(s: dict[str, Any]) -> float:
    t = obj(s.get("time"))
    vals = [v for k in ("busy", "idle", "created") if isinstance(v := t.get(k), int | float)]
    return max(vals) / 1000 if vals else 0.0


def sessions_from(active: Any, listing: Any, now: float) -> list[dict[str, Any]]:
    """Active sessions first, then today's others (newest first), at most 6."""
    active_ids = set(active) if isinstance(active, dict) else set()
    out: list[dict[str, Any]] = []
    for s in arr(listing):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            continue
        last = _last_active(s)
        is_active = s["id"] in active_ids
        if not is_active and now - last > 86400:
            continue
        loc = obj(s.get("location"))
        model = obj(s.get("model"))
        out.append(
            {
                "id": s["id"],
                "title": str(s.get("title") or "Untitled"),
                "cwd": str(loc.get("directory") or ""),
                "model": str(model.get("id") or ""),
                "active": is_active,
                "last": last,
            }
        )
    out.sort(key=lambda s: (not s["active"], -s["last"]))
    return out[:6]


def check(ctx: Context) -> SourceResult:
    """The command-line program is `opencode`, or the copy inside the desktop app (harnesses.opencode_cli finds it)."""
    exe = harnesses.opencode_cli()
    app = harnesses.opencode_app()
    base = {"cli": exe or "", "app": str(app or "")}
    if not exe:
        return SourceResult("opencode", ok=True, data={**base, "installed": app is not None, "running": False})
    try:
        r = procs.run([exe, "service", "status"], timeout=8)
    except procs.ToolMissing:
        return SourceResult("opencode", ok=True, data={**base, "installed": app is not None, "running": False})
    except procs.ToolTimeout:
        return SourceResult.fail("opencode", "OpenCode did not answer in 8 s", installed=True, **base)
    m = URL.search(r.out)
    if r.code != 0 or not m:
        return SourceResult("opencode", ok=True, data={**base, "installed": True, "running": False, "sessions": []})
    try:
        active = _api(exe, "/api/session/active", 8)
        listing = _api(exe, "/api/session", 8)
    except (procs.ToolTimeout, procs.ToolMissing, ValueError, AttributeError):
        return SourceResult(
            "opencode",
            ok=True,
            data={**base, "installed": True, "running": True, "url": m.group(0), "sessions": None},
            error="sessions could not be read",
        )
    return SourceResult(
        "opencode",
        ok=True,
        data={
            **base,
            "installed": True,
            "running": True,
            "url": m.group(0),
            "sessions": sessions_from(active, listing, time.time()),
        },
    )
