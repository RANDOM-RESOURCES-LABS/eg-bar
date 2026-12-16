"""Where harnesses live on any computer: the known command-line harnesses, the desktop apps, and how to tell their
processes apart. One table, used by every source; nothing here is about one person's computer.

A harness is found by any of: its program on the PATH or in the usual install folders (npm, pnpm, Bun, Deno, Cargo,
Volta, nvm, Homebrew, Scoop, WinGet...), its data folder in the home folder, or a running process (its program name,
or its package name when it runs through Node, Python, Bun or Deno). A running process also tells where it is
installed, so a tool in a folder EG Bar does not know is still found while it runs."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from egbar.config import home


@dataclass(frozen=True)
class Known:
    program: str  # its key (cli:<program>) and the name you type to start it
    name: str
    markers: tuple[str, ...] = ()  # package names seen in the command line when it runs through an interpreter
    data: tuple[tuple[str, str], ...] = ()  # (environment variable that moves it, usual folder under home)
    apps: tuple[str, ...] = ()  # its desktop app's name(s), as installed (e.g. "Kimi Code" -> Kimi Code.app)


# Harness command-line tools EG Bar knows. Shown only once found on this computer.
KNOWN: tuple[Known, ...] = (
    Known("codex", "Codex", ("@openai/codex",), (("CODEX_HOME", ".codex"),), ("Codex",)),
    Known("gemini", "Gemini CLI", ("@google/gemini-cli",), (("", ".gemini"),)),
    Known(
        "kimi",
        "Kimi Code",
        ("@moonshot-ai/kimi-code", "kimi-cli", "kimi_cli"),
        (("KIMI_CODE_HOME", ".kimi-code"), ("", ".kimi")),
        ("Kimi Code",),
    ),
    Known("qwen", "Qwen Code", ("@qwen-code/qwen-code",), (("", ".qwen"),)),
    Known("aider", "Aider", ("aider-chat",)),
    Known("goose", "Goose"),
    Known("cursor-agent", "Cursor Agent"),
    Known("crush", "Crush", ("@charmland/crush",)),
    Known("amp", "Amp", ("@sourcegraph/amp",)),
    Known("copilot", "Copilot CLI", ("@github/copilot",)),
)
BY_PROGRAM = {k.program: k for k in KNOWN}

CLAUDE_CODE_MARKERS = ("@anthropic-ai/claude-code",)


def data_dir(k: Known) -> Path | None:
    """The tool's data folder when it exists (its environment variable first, then the usual place)."""
    h = home()
    for env, rel in k.data:
        if env and (v := os.environ.get(env)) and Path(v).is_dir():
            return Path(v)
        if (h / rel).is_dir():
            return h / rel
    return None


def app_roots(names: tuple[str, ...]) -> list[Path]:
    """Where a desktop app with one of these names is usually installed: the .app on a Mac, its folder on Windows
    (per user or for everyone). Linux desktop apps have no common place, so they are found only while running."""
    out: list[Path] = []
    for n in names:
        if sys.platform == "darwin":
            out += _mac_apps(n)
        elif sys.platform == "win32":
            out += [_local() / "Programs" / n, *(p / n for p in _program_files())]
    return out


def installed_app(names: tuple[str, ...]) -> Path | None:
    for root in app_roots(names):
        try:
            if root.is_dir():
                return root
        except OSError:
            continue
    return None


def app_process(exe: str, root: Path) -> bool:
    """The process is the app's own main program (not a helper): <app>/Contents/MacOS/* on a Mac, <folder>/<name>.exe
    (also inside a versioned subfolder) on Windows."""
    if not exe:
        return False
    try:
        real = Path(os.path.realpath(exe))
        base = Path(os.path.realpath(root))
    except (OSError, ValueError):
        return False
    if sys.platform == "darwin":
        return real.parent == base / "Contents" / "MacOS"
    return real.is_relative_to(base) and real.name.lower() == f"{root.name.lower()}.exe"


def claude_dir() -> Path:
    """Claude Code's own folder: CLAUDE_CONFIG_DIR when set, else ~/.claude."""
    if v := os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(v).expanduser()
    return home() / ".claude"


def _local() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def _program_files() -> list[Path]:
    out = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432")]
    return [Path(p) for p in dict.fromkeys(out) if p]


def _mac_apps(name: str) -> list[Path]:
    return [Path("/Applications") / f"{name}.app", Path.home() / "Applications" / f"{name}.app"]


def claude_app_candidates() -> list[Path]:
    """Where the Claude desktop app's main program usually is. Linux has no Claude desktop app."""
    if sys.platform == "darwin":
        return [app / "Contents" / "MacOS" / "Claude" for app in _mac_apps("Claude")]
    if sys.platform == "win32":
        out = [_local() / "AnthropicClaude" / "claude.exe", _local() / "Programs" / "Claude" / "Claude.exe"]
        out += [p / "Claude" / "Claude.exe" for p in _program_files()]
        return out
    return []


def opencode_app_candidates() -> list[Path]:
    """Where the OpenCode desktop app usually is."""
    if sys.platform == "darwin":
        return [app / "Contents" / "MacOS" / "OpenCode" for app in _mac_apps("OpenCode")]
    if sys.platform == "win32":
        names = ("OpenCode", "opencode")
        out = [_local() / "Programs" / n / "OpenCode.exe" for n in names]
        out += [_local() / n / "OpenCode.exe" for n in names]
        out += [p / "OpenCode" / "OpenCode.exe" for p in _program_files()]
        return out
    return [Path("/usr/bin/opencode-desktop"), Path("/opt/OpenCode/opencode-desktop"), Path("/opt/OpenCode/OpenCode")]


def opencode_cli_candidates() -> list[Path]:
    """The command-line program the OpenCode desktop app carries inside it (it runs its service with it)."""
    if sys.platform == "darwin":
        return [app / "Contents" / "Resources" / "opencode-cli" for app in _mac_apps("OpenCode")]
    out = [
        p.parent / ("opencode-cli.exe" if sys.platform == "win32" else "opencode-cli")
        for p in opencode_app_candidates()
    ]
    if sys.platform != "win32":
        out += [Path("/usr/bin/opencode-cli"), Path("/usr/lib/opencode/opencode-cli")]
    return out


def opencode_cli() -> str | None:
    """OpenCode's command-line program: `opencode` on the PATH or in the usual folders, else the copy inside the
    desktop app, else the program of a running OpenCode service (wherever it was installed)."""
    from egbar import procs

    if found := procs.find_tool("opencode"):
        return found
    if inside := first_file(opencode_cli_candidates()):
        return str(inside)
    try:
        table = procs.processes()
    except Exception:  # the process list is a last resort; unreadable = not found
        return None
    for p in table:
        base = Path(p.exe.replace("\\", "/")).name.lower().removesuffix(".exe") if p.exe else ""
        if base in ("opencode", "opencode-cli") and os.access(p.exe, os.X_OK):
            return p.exe
    return None


def opencode_app() -> Path | None:
    return first_file(opencode_app_candidates())


def first_file(paths: list[Path]) -> Path | None:
    for p in paths:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None
