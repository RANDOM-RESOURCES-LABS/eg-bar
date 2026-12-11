"""Harness command-line tools by program name: the known ones (egbar.items.KNOWN_CLIS) and the owner's own
(Settings > Other harnesses). For each: installed (on the PATH or in the usual folders) and how many are running.

A tool written in Node, Python, Bun or Deno runs as that interpreter, so its script name is matched too."""

from __future__ import annotations

import os
from typing import Any

import psutil

from egbar import procs
from egbar.items import KNOWN_CLIS
from egbar.model import SourceResult
from egbar.sources import Context

INTERPRETERS = {"node", "python", "python3", "bun", "deno"}
SCRIPT_EXTS = ("", ".js", ".mjs", ".cjs", ".py", ".ts")


def _base(path: str) -> str:
    name = os.path.basename(path).lower()
    for ext in (".exe", ".cmd", ".bat"):
        name = name.removesuffix(ext)
    return name


def program_of(name: str, cmdline: list[str]) -> set[str]:
    """Names a process can count as: its own name, and for an interpreter the script it runs."""
    names = {_base(name)} if name else set()
    if cmdline:
        names.add(_base(cmdline[0]))
    first = _base(name or (cmdline[0] if cmdline else ""))
    if first.rstrip("0123456789.") in INTERPRETERS:
        for arg in cmdline[1:3]:
            if arg.startswith("-"):
                continue
            base = _base(arg)
            for ext in SCRIPT_EXTS:
                if ext and base.endswith(ext):
                    base = base.removesuffix(ext)
            names.add(base)
            break
    return names


def running_counts(programs: set[str]) -> dict[str, int]:
    counts = dict.fromkeys(programs, 0)
    me = os.getpid()
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            info = p.info
            if info.get("pid") == me:
                continue
            names = program_of(str(info.get("name") or ""), [str(a) for a in info.get("cmdline") or []])
        except (psutil.Error, OSError):
            continue
        for prog in names & programs:
            counts[prog] += 1
    return counts


def check(ctx: Context) -> SourceResult:
    wanted: dict[str, tuple[str, bool]] = {prog: (name, False) for prog, name in KNOWN_CLIS}
    for h in ctx.config.harnesses:
        wanted[h.program] = (h.name, True)
    try:
        counts = running_counts({p.lower() for p in wanted})
    except (psutil.Error, OSError) as e:
        return SourceResult.fail("clis", f"processes could not be read ({type(e).__name__})")
    tools: list[dict[str, Any]] = []
    for prog, (name, custom) in wanted.items():
        path = procs.find_tool(prog)
        tools.append(
            {
                "program": prog,
                "name": name,
                "custom": custom,
                "installed": path is not None,
                "path": path or "",
                "running": counts.get(prog.lower(), 0),
            }
        )
    return SourceResult("clis", True, {"tools": tools})
