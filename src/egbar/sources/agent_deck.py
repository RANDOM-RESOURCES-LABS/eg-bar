"""Agent Deck sessions (`agent-deck status --json`, `list --json`). Hidden when Agent Deck is not installed."""

from __future__ import annotations

import json
from typing import Any

from egbar import procs
from egbar.model import SourceResult
from egbar.sources import Context, arr

KINDS = ("running", "waiting", "idle", "error", "stopped")


def parse(status_text: str, list_text: str) -> dict[str, Any]:
    st = json.loads(status_text)
    if not isinstance(st, dict):
        raise ValueError("status")
    counts = {k: v for k in KINDS if isinstance(v := st.get(k), int) and not isinstance(v, bool)}
    sessions = []
    listing = json.loads(list_text)
    for s in arr(listing):
        if not isinstance(s, dict) or s.get("archived") is True or not isinstance(s.get("id"), str):
            continue
        sessions.append(
            {
                "id": s["id"],
                "title": str(s.get("title") or s["id"]),
                "cwd": str(s.get("path") or ""),
                "tool": str(s.get("tool") or ""),
                "status": str(s.get("status") or "unknown"),
                "claude_session_id": str(s.get("claude_session_id") or ""),
                "last": str(s.get("last_activity_at") or ""),
            }
        )
    order = {"running": 0, "waiting": 1, "idle": 2, "error": 3}
    sessions.sort(key=lambda s: s["last"], reverse=True)  # newest first within each status (stable sort below)
    sessions.sort(key=lambda s: order.get(s["status"], 4))
    return {
        "counts": counts,
        "total": st.get("total") if isinstance(st.get("total"), int) else len(sessions),
        "sessions": sessions,
    }


def check(ctx: Context) -> SourceResult:
    try:
        st = procs.run(["agent-deck", "status", "--json"], timeout=8)
        ls = procs.run(["agent-deck", "list", "--json"], timeout=8)
    except procs.ToolMissing:
        return SourceResult("agent_deck", ok=True, data={"installed": False})
    except procs.ToolTimeout:
        return SourceResult.fail("agent_deck", "Agent Deck did not answer in 8 s", installed=True)
    if st.code != 0 or ls.code != 0:
        return SourceResult.fail("agent_deck", "Agent Deck could not list its sessions", installed=True)
    try:
        data = parse(st.out, ls.out)
    except ValueError:
        return SourceResult.fail("agent_deck", "Agent Deck gave unreadable output", installed=True)
    return SourceResult("agent_deck", ok=True, data={"installed": True, **data})
