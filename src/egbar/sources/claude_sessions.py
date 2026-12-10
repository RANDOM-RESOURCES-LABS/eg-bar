"""Live Claude Code sessions from ~/.claude/sessions/<pid>.json. A file whose process is gone (or whose pid now
belongs to a newer process) is ignored. Only the .json files are read; the .key files beside them never are."""

from __future__ import annotations

import json
from typing import Any

import psutil

from egbar.config import home
from egbar.model import SourceResult
from egbar.sources import Context


def alive(pid: int, started_ms: Any) -> bool:
    """True when pid runs and is the same process that wrote the file (not a reused pid)."""
    try:
        p = psutil.Process(pid)
        created = p.create_time()
    except psutil.NoSuchProcess:
        return False
    except (psutil.AccessDenied, psutil.ZombieProcess):
        return True  # it exists; we just may not look at it
    except (OSError, ValueError):
        return False
    if isinstance(started_ms, int | float) and not isinstance(started_ms, bool):
        return created <= started_ms / 1000 + 60
    return True


def check(ctx: Context) -> SourceResult:
    d = home() / ".claude" / "sessions"
    if not d.is_dir():
        return SourceResult("claude_sessions", ok=True, data={"sessions": [], "installed": False})
    sessions: list[dict[str, Any]] = []
    try:
        files = sorted(d.glob("*.json"))
    except OSError:
        return SourceResult.fail("claude_sessions", "the Claude sessions folder could not be read")
    for f in files:
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(s, dict):
            continue
        pid = s.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            continue
        if not alive(pid, s.get("startedAt")):
            continue
        entry = str(s.get("entrypoint") or "")
        sessions.append(
            {
                "pid": pid,
                "id": str(s.get("sessionId") or ""),
                "name": str(s.get("name") or "Untitled"),
                "cwd": str(s.get("cwd") or ""),
                "status": str(s.get("status") or "unknown"),
                "kind": str(s.get("kind") or ""),
                "desktop": entry == "claude-desktop",
                "updated": s.get("updatedAt") if isinstance(s.get("updatedAt"), int | float) else 0,
            }
        )
    sessions.sort(key=lambda s: (s["status"] != "busy", -s["updated"]))
    return SourceResult("claude_sessions", ok=True, data={"sessions": sessions, "installed": True})
