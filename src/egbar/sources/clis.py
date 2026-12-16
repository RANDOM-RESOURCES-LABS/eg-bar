"""Harness command-line tools by program name: the known ones (egbar.harnesses.KNOWN) and the owner's own
(Settings > Your harnesses). For each: installed (on the PATH, in the usual install folders, its data folder, or seen
running) and how many are running.

A tool written in Node, Python, Bun or Deno runs as that interpreter, so its script name and its package name
(e.g. @moonshot-ai/kimi-code) are matched too."""

from __future__ import annotations

import os
from typing import Any

import psutil

from egbar import harnesses, procs
from egbar.model import SourceResult
from egbar.sources import Context

INTERPRETERS = {"node", "nodejs", "python", "python3", "pythonw", "bun", "deno"}
SCRIPT_EXTS = (".js", ".mjs", ".cjs", ".py", ".ts")


def _base(path: str) -> str:
    name = os.path.basename(path.replace("\\", "/")).lower()
    for ext in (".exe", ".cmd", ".bat"):
        name = name.removesuffix(ext)
    return name


def is_interpreter(name: str, cmdline: tuple[str, ...] | list[str]) -> bool:
    first = _base(name or (cmdline[0] if cmdline else ""))
    return first.rstrip("0123456789.") in INTERPRETERS


def program_of(name: str, cmdline: tuple[str, ...] | list[str]) -> set[str]:
    """Names a process can count as: its own name, and for an interpreter the script it runs."""
    names = {_base(name)} if name else set()
    if cmdline:
        names.add(_base(cmdline[0]))
    if is_interpreter(name, cmdline):
        script = script_of(cmdline)
        if script:
            base = _base(script)
            for ext in SCRIPT_EXTS:
                base = base.removesuffix(ext)
            names.add(base)
    return names


def script_of(cmdline: tuple[str, ...] | list[str]) -> str:
    """The script an interpreter runs (its first argument that is not an option)."""
    return next((a for a in cmdline[1:3] if not a.startswith("-")), "")


def has_marker(cmdline: tuple[str, ...] | list[str], markers: tuple[str, ...]) -> bool:
    if not markers:
        return False
    text = " ".join(cmdline[:4]).replace("\\", "/").lower()
    return any(m.lower() in text for m in markers)


def match(p: procs.Proc, program: str, markers: tuple[str, ...]) -> bool:
    if program in program_of(p.name, p.cmdline):
        return True
    return is_interpreter(p.name, p.cmdline) and has_marker(p.cmdline, markers)


def where_running(p: procs.Proc) -> str:
    """The file a running harness was started from (its script when it runs through an interpreter)."""
    if is_interpreter(p.name, p.cmdline):
        return script_of(p.cmdline)
    return p.exe or (p.cmdline[0] if p.cmdline else "")


def check(ctx: Context) -> SourceResult:
    wanted: dict[str, tuple[str, bool]] = {k.program: (k.name, False) for k in harnesses.KNOWN}
    for h in ctx.config.harnesses:
        wanted[h.program] = (h.name, True)
    try:
        table = procs.processes()
    except (psutil.Error, OSError) as e:
        return SourceResult.fail("clis", f"processes could not be read ({type(e).__name__})")
    tools: list[dict[str, Any]] = []
    for prog, (name, custom) in wanted.items():
        known = harnesses.BY_PROGRAM.get(prog)
        markers = known.markers if known else ()
        app = harnesses.installed_app(known.apps) if known else None
        app_procs = {p.pid for p in table if app is not None and harnesses.app_process(p.exe, app)}
        # the desktop app's own program (e.g. Codex.app's "Codex") is "app open", not a running command-line tool
        running = [p for p in table if p.pid not in app_procs and match(p, prog.lower(), markers)]
        path = procs.find_tool(prog) or (where_running(running[0]) if running else None)
        data = harnesses.data_dir(known) if known else None
        app_open = bool(app_procs)
        tools.append(
            {
                "program": prog,
                "name": name,
                "custom": custom,
                "installed": bool(path or data or app),
                "path": path or "",
                "data": str(data) if data else "",
                "app": str(app) if app else "",
                "app_open": app_open,
                "running": len(running),
            }
        )
    return SourceResult("clis", True, {"tools": tools})
