"""Windows: apps from their usual install folders, Windows Terminal (or cmd), HKCU Run for start at login.
Notifications come from the tray icon (return False)."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from pathlib import Path

from egbar import procs
from egbar.platform import OpenFailed, spawn

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "EG Bar"


def _local() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def _first(paths: list[Path]) -> Path | None:
    return next((p for p in paths if p.is_file()), None)


def open_claude() -> None:
    exe = _first([_local() / "AnthropicClaude" / "claude.exe", _local() / "Programs" / "Claude" / "Claude.exe"])
    if not exe:
        raise OpenFailed("the Claude app was not found on this PC")
    spawn([str(exe)])


def open_opencode() -> None:
    exe = _first(
        [_local() / "Programs" / "OpenCode" / "OpenCode.exe", _local() / "Programs" / "opencode" / "OpenCode.exe"]
    )
    if exe:
        spawn([str(exe)])
        return
    open_terminal(str(Path.home()), ["opencode"])


def open_terminal(cwd: str, argv: list[str] | None) -> None:
    wt = procs.find_tool("wt")
    if argv is not None:
        exe = procs.find_tool(argv[0])
        if not exe:
            raise OpenFailed(f"{argv[0]} is not installed")
        argv = [exe, *argv[1:]]
    if wt:
        spawn([wt, "-d", cwd, *(argv or [])])
        return
    comspec = os.environ.get("COMSPEC") or r"C:\Windows\System32\cmd.exe"
    inner = subprocess.list2cmdline(argv) if argv else ""
    spawn([comspec, "/c", "start", "", "/D", cwd, comspec, "/k", *([inner] if inner else [])])


def agent_deck_switch(session_id: str) -> None:
    open_terminal(str(Path.home()), ["agent-deck", "switch", session_id])


def _cmdline(argv: list[str]) -> str:
    return subprocess.list2cmdline(argv)


def autostart_enabled(argv: list[str]) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, VALUE)
    except OSError:
        return False
    return value == _cmdline(argv)


def autostart_note(argv: list[str]) -> str:
    return ""


def set_autostart(on: bool, argv: list[str]) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, _cmdline(argv))
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(k, VALUE)


def setup_notifications() -> None:
    return None


def notify(title: str, body: str) -> bool:
    return False
