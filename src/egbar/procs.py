"""Run the owner's command-line tools safely: argv lists only, hard timeout (the child is killed), no shell."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil

from egbar.config import home


def _extra_dirs() -> list[Path]:
    """A LaunchAgent / login item starts with a bare PATH, so look where the tools are usually installed too."""
    h = home()
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or h / "AppData" / "Local")
        return [
            h / ".local" / "bin",
            local / "Programs" / "opencode",
            Path(os.environ.get("PROGRAMFILES") or r"C:\Program Files") / "Tailscale",
            Path(os.environ.get("SYSTEMROOT") or r"C:\Windows") / "System32" / "OpenSSH",
            Path(os.environ.get("PROGRAMFILES") or r"C:\Program Files") / "GitHub CLI",
        ]
    return [
        h / ".local" / "bin",
        h / ".opencode" / "bin",
        Path("/usr/local/bin"),
        Path("/opt/homebrew/bin"),
        Path("/usr/bin"),
        Path("/bin"),
        Path("/Applications/Tailscale.app/Contents/MacOS"),
    ]


def find_tool(name: str) -> str | None:
    """Full path of a tool, or None when it is not installed."""
    found = shutil.which(name)
    if found:
        return found
    exts = [".exe", ".cmd", ".bat", ""] if sys.platform == "win32" else [""]
    for d in _extra_dirs():
        for ext in exts:
            p = d / f"{name}{ext}"
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    return None


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str


class ToolMissing(Exception):
    """The tool is not installed on this computer."""


class ToolTimeout(Exception):
    """The tool did not finish in time and was stopped."""


def run(argv: list[str], timeout: float, stdin: str | None = None, cwd: str | None = None) -> Ran:
    """Run argv[0] (looked up with find_tool) with a hard timeout. Secrets go in on stdin, never in argv."""
    exe = argv[0] if os.path.isabs(argv[0]) else find_tool(argv[0])
    if not exe:
        raise ToolMissing(argv[0])
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        proc = subprocess.Popen(
            [exe, *argv[1:]],
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd,
            creationflags=flags,
        )
    except FileNotFoundError as e:
        raise ToolMissing(argv[0]) from e
    try:
        out, err = proc.communicate(input=stdin, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        _kill_tree(proc)
        raise ToolTimeout(argv[0]) from e
    return Ran(proc.returncode, out or "", err or "")


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    """Stop the tool and anything it started (a .cmd shim or wrapper script would otherwise keep the pipes open)."""
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except (psutil.Error, OSError):
        children = []
    for c in children:
        with contextlib.suppress(psutil.Error, OSError):
            c.kill()
    proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired, OSError, ValueError):
        proc.communicate(timeout=5)
