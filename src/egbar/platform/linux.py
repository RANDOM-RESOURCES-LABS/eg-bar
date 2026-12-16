"""Linux (built in CI, not yet tried on a real desktop): the desktop's terminal, XDG autostart.
Notifications come from the tray icon (return False)."""

from __future__ import annotations

import shlex
from pathlib import Path

from egbar import procs
from egbar.harnesses import opencode_app, opencode_cli
from egbar.platform import OpenFailed, spawn

TERMINALS = (  # name, flag before the command to run
    ("x-terminal-emulator", "-e"),
    ("gnome-terminal", "--"),
    ("konsole", "-e"),
    ("xfce4-terminal", "-x"),
    ("kitty", ""),
    ("alacritty", "-e"),
    ("xterm", "-e"),
)


def autostart_path() -> Path:
    return Path.home() / ".config" / "autostart" / "egbar.desktop"


def open_claude() -> None:
    spawn(["xdg-open", "https://claude.ai"])  # no Claude desktop app on Linux


def open_opencode() -> None:
    app = opencode_app()
    if app is not None:
        spawn([str(app)])
        return
    exe = opencode_cli()
    if not exe:
        raise OpenFailed("OpenCode is not installed")
    open_terminal(str(Path.home()), [exe])


def open_terminal(cwd: str, argv: list[str] | None) -> None:
    for name, flag in TERMINALS:
        term = procs.find_tool(name)
        if not term:
            continue
        if argv is None:
            spawn([term], cwd=cwd)
        else:
            exe = procs.find_tool(argv[0])
            if not exe:
                raise OpenFailed(f"{argv[0]} is not installed")
            spawn([term, *([flag] if flag else []), exe, *argv[1:]], cwd=cwd)
        return
    raise OpenFailed("no terminal app was found")


def agent_deck_switch(session_id: str) -> None:
    open_terminal(str(Path.home()), ["agent-deck", "switch", session_id])


def _entry(argv: list[str]) -> str:
    return (
        "[Desktop Entry]\nType=Application\nName=EG Bar\nComment=Status of the AI setup\n"
        f"Exec={shlex.join(argv)}\nX-GNOME-Autostart-enabled=true\nTerminal=false\n"
    )


def autostart_enabled(argv: list[str]) -> bool:
    try:
        return autostart_path().read_text(encoding="utf-8") == _entry(argv)
    except OSError:
        return False


def autostart_note(argv: list[str]) -> str:
    return ""


def set_autostart(on: bool, argv: list[str]) -> None:
    p = autostart_path()
    if not on:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".desktop.tmp")
    tmp.write_text(_entry(argv), encoding="utf-8")
    tmp.replace(p)


def setup_notifications() -> None:
    return None


def notify(title: str, body: str) -> bool:
    return False
