"""macOS: apps by bundle id, Terminal, LaunchAgent com.eg.egbar (same label as the old EG Bar, so it replaces it),
notifications through UNUserNotificationCenter when running as the app bundle (osascript otherwise)."""

from __future__ import annotations

import plistlib
import shlex
import subprocess
from pathlib import Path

from egbar import procs
from egbar.harnesses import opencode_app, opencode_cli
from egbar.platform import OpenFailed, cocoa, spawn

LABEL = "com.eg.egbar"
CLAUDE_ID = "com.anthropic.claudefordesktop"


def agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def open_claude() -> None:
    spawn(["/usr/bin/open", "-b", CLAUDE_ID])


def open_opencode() -> None:
    app = opencode_app()
    if app is not None:
        spawn(["/usr/bin/open", str(app.parents[2])])  # .../OpenCode.app/Contents/MacOS/OpenCode -> the .app
        return
    exe = opencode_cli()
    if not exe:
        raise OpenFailed("OpenCode is not installed")
    open_terminal(str(Path.home()), [exe])


def _applescript_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def open_terminal(cwd: str, argv: list[str] | None) -> None:
    if argv is None:
        spawn(["/usr/bin/open", "-a", "Terminal", cwd])
        return
    exe = procs.find_tool(argv[0]) or argv[0]
    cmd = f"cd {shlex.quote(cwd)} && {shlex.join([exe, *argv[1:]])}"
    script = f'tell application "Terminal"\nactivate\ndo script {_applescript_string(cmd)}\nend tell'
    spawn(["/usr/bin/osascript", "-e", script])


def agent_deck_switch(session_id: str) -> None:
    """`agent-deck switch` shows the session in the Agent Deck app; without the app it needs a terminal."""
    try:
        r = procs.run(["agent-deck", "switch", session_id], timeout=8)
    except procs.ToolMissing as e:
        raise OpenFailed("Agent Deck is not installed") from e
    except procs.ToolTimeout:
        r = None
    if r is None or r.code != 0:
        open_terminal(str(Path.home()), ["agent-deck", "switch", session_id])


def autostart_enabled(argv: list[str]) -> bool:
    try:
        with open(agent_path(), "rb") as f:
            d = plistlib.load(f)
    except (OSError, plistlib.InvalidFileException):
        return False
    return d.get("ProgramArguments") == argv


def autostart_note(argv: list[str]) -> str:
    try:
        with open(agent_path(), "rb") as f:
            d = plistlib.load(f)
    except (OSError, plistlib.InvalidFileException):
        return ""
    args = d.get("ProgramArguments") or []
    if args != argv:
        return f"Start at login currently opens another copy: {args[0] if args else 'unknown'}"
    return ""


def set_autostart(on: bool, argv: list[str]) -> None:
    """Write or remove the LaunchAgent. It takes effect at the next login (no second copy is started now)."""
    p = agent_path()
    if not on:
        if autostart_enabled(argv):
            p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "Label": LABEL,
        "ProgramArguments": argv,
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},  # restart after a crash, stay quit after Quit
        "ProcessType": "Interactive",
    }
    tmp = p.with_suffix(".plist.tmp")
    with open(tmp, "wb") as f:
        plistlib.dump(data, f)
    tmp.replace(p)


_un_ready = False


def _bundled() -> bool:
    try:
        fd = cocoa.foundation()

        return bool(fd.NSBundle.mainBundle().bundleIdentifier())
    except Exception:
        return False


def setup_notifications() -> None:
    global _un_ready
    if not _bundled():
        return
    try:
        un = cocoa.user_notifications()

        center = un.UNUserNotificationCenter.currentNotificationCenter()
        center.requestAuthorizationWithOptions_completionHandler_(
            un.UNAuthorizationOptionAlert | un.UNAuthorizationOptionSound, lambda granted, err: None
        )
        _un_ready = True
    except Exception:
        _un_ready = False


def notify(title: str, body: str) -> bool:
    if _un_ready:
        try:
            un = cocoa.user_notifications()

            c = un.UNMutableNotificationContent.alloc().init()
            c.setTitle_(title)
            c.setBody_(body)
            c.setSound_(un.UNNotificationSound.defaultSound())
            req = un.UNNotificationRequest.requestWithIdentifier_content_trigger_(body, c, None)
            un.UNUserNotificationCenter.currentNotificationCenter().addNotificationRequest_withCompletionHandler_(
                req, lambda err: None
            )
            return True
        except Exception:
            pass
    script = f"display notification {_applescript_string(body)} with title {_applescript_string(title)}"
    try:
        subprocess.Popen(
            ["/usr/bin/osascript", "-e", script],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True
