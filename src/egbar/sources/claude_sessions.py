"""Claude Code and the Claude desktop app.

Live Claude Code sessions come from <Claude folder>/sessions/<pid>.json (the folder is CLAUDE_CONFIG_DIR when set,
else ~/.claude). A file whose process is gone (or whose pid now belongs to a newer process) is ignored. Only the
.json files are read; the .key files beside them never are. Where that folder does not exist (an older Claude Code,
another setup) the running `claude` processes are counted instead, so Claude Code still shows.

The desktop app is found in its usual install folder or by its running process."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import psutil

from egbar import harnesses, procs
from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.clis import is_interpreter, match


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


def _same(a: str, b: Path) -> bool:
    try:
        return bool(a) and os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False


def _inside(exe: str, folder: Path) -> bool:
    try:
        return bool(exe) and Path(os.path.realpath(exe)).is_relative_to(os.path.realpath(folder))
    except (OSError, ValueError):
        return False


def app_running(table: list[procs.Proc], app: Path | None) -> bool:
    """The app's own program is running (on Windows the launcher starts it from a versioned folder beside it)."""
    if app is None:
        return False
    name = app.name.lower()
    return any(_same(p.exe, app) or (_inside(p.exe, app.parent) and Path(p.exe).name.lower() == name) for p in table)


def code_processes(table: list[procs.Proc], app: Path | None) -> int:
    """Claude Code programs running (not the desktop app, whose program on a Mac or PC is also called Claude)."""
    n = 0
    for p in table:
        if not match(p, "claude", harnesses.CLAUDE_CODE_MARKERS):
            continue
        if app is not None and not is_interpreter(p.name, p.cmdline) and _inside(p.exe, app.parent):
            continue  # the desktop app itself (Windows keeps its helpers beside it)
        if app is not None and _same(p.exe, app):
            continue
        n += 1
    return n


def read_sessions(d: Path) -> list[dict[str, Any]]:
    sessions: list[dict[str, Any]] = []
    for f in sorted(d.glob("*.json")):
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
    return sessions


def check(ctx: Context) -> SourceResult:
    folder = harnesses.claude_dir()
    d = folder / "sessions"
    app = harnesses.first_file(harnesses.claude_app_candidates())
    try:
        table = procs.processes()
    except (psutil.Error, OSError):
        table = []
    app_data = {"installed": app is not None, "running": app_running(table, app), "path": str(app or "")}
    cli = procs.find_tool("claude")
    base = {"app": app_data, "folder": str(folder), "cli": cli or ""}
    if not d.is_dir():
        running = code_processes(table, app)
        installed = bool(cli or running or folder.is_dir())
        return SourceResult(
            "claude_sessions",
            ok=True,
            data={**base, "sessions": None, "running": running, "installed": installed},
        )
    try:
        sessions = read_sessions(d)
    except OSError:
        return SourceResult.fail("claude_sessions", "the Claude sessions folder could not be read", **base)
    return SourceResult("claude_sessions", ok=True, data={**base, "sessions": sessions, "installed": True})
