"""What differs per OS: opening apps, terminals and sessions; start at login; notifications.

Every command is an argv list (no shell); ids and folders from the tools are checked before use."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from egbar import procs
from egbar.model import Action

SAFE_ID = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")


class OpenFailed(Exception):
    """Plain sentence for the screen: what could not be opened and why."""


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def self_argv() -> list[str]:
    """How to start this app again: the bundle's executable, or this Python running the package."""
    return [sys.executable] if frozen() else [sys.executable, "-m", "egbar"]


def spawn(argv: list[str], cwd: str | None = None) -> None:
    """Start a program detached from EG Bar (it keeps running if EG Bar quits)."""
    exe = argv[0] if os.path.isabs(argv[0]) else procs.find_tool(argv[0])
    if not exe:
        raise OpenFailed(f"{argv[0]} is not installed")
    kw: dict[str, object] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    try:
        subprocess.Popen([exe, *argv[1:]], cwd=cwd or None, **kw)  # type: ignore[call-overload]
    except OSError as e:
        raise OpenFailed(f"could not start {Path(exe).name}") from e


def safe_id(value: str) -> str:
    if not SAFE_ID.match(value):
        raise OpenFailed("that session id looks wrong, so it was not opened")
    return value


def safe_dir(value: str) -> str:
    if value and Path(value).is_dir():
        return value
    return str(Path.home())


def _impl():
    if sys.platform == "darwin":
        from egbar.platform import mac as impl
    elif sys.platform == "win32":
        from egbar.platform import windows as impl
    else:
        from egbar.platform import linux as impl
    return impl


def open_action(a: Action) -> None:
    """Carry out a click. URLs are handled by the UI (QDesktopServices); everything else comes here."""
    impl = _impl()
    if a.kind == "claude_app":
        impl.open_claude()
    elif a.kind == "opencode_app":
        impl.open_opencode()
    elif a.kind == "terminal":
        impl.open_terminal(safe_dir(a.cwd), None)
    elif a.kind == "opencode_session":
        from egbar.harnesses import opencode_cli

        exe = opencode_cli()
        if not exe:
            raise OpenFailed("OpenCode is not installed")
        impl.open_terminal(safe_dir(a.cwd), [exe, "-s", safe_id(a.target)])
    elif a.kind == "agent_deck":
        if a.target:
            impl.agent_deck_switch(safe_id(a.target))
        else:
            impl.open_terminal(str(Path.home()), ["agent-deck"])
    else:
        raise OpenFailed(f"nothing to open for {a.kind}")


def autostart_enabled() -> bool:
    return _impl().autostart_enabled(self_argv())


def set_autostart(on: bool) -> None:
    _impl().set_autostart(on, self_argv())


def autostart_note() -> str:
    """Why start at login may not be what the user expects (for the Settings window)."""
    return _impl().autostart_note(self_argv())


def notify(title: str, body: str) -> bool:
    """Native notification where the tray cannot do it (Mac). False = let the tray icon show it."""
    return _impl().notify(title, body)


def setup_notifications() -> None:
    _impl().setup_notifications()
