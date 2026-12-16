"""Where harnesses live: data folders (moved by their environment variable), desktop apps told apart from their
helpers, and OpenCode's program found inside its app or from its running service."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from egbar import harnesses, procs
from egbar.sources import Context, clis


def test_data_folder_follows_its_environment_variable(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kimi = harnesses.BY_PROGRAM["kimi"]
    assert harnesses.data_dir(kimi) is None  # nothing there: not found
    (home / ".kimi").mkdir(parents=True)
    assert harnesses.data_dir(kimi) == home / ".kimi"  # the older folder still counts
    moved = home / "elsewhere"
    moved.mkdir()
    monkeypatch.setenv("KIMI_CODE_HOME", str(moved))
    assert harnesses.data_dir(kimi) == moved
    monkeypatch.setenv("KIMI_CODE_HOME", str(home / "missing"))  # set but not there: the usual places
    assert harnesses.data_dir(kimi) == home / ".kimi"


def test_claude_dir_follows_claude_config_dir(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert harnesses.claude_dir() == home / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / "cc"))
    assert harnesses.claude_dir() == home / "cc"


@pytest.mark.skipif(sys.platform == "win32", reason="Mac/Linux app layout")
def test_app_main_program_not_its_helpers(tmp_path: Path) -> None:
    app = tmp_path / "Codex.app"
    main = app / "Contents" / "MacOS" / "Codex"
    helper = app / "Contents" / "Frameworks" / "Codex Helper.app" / "Contents" / "MacOS" / "Codex Helper"
    for p in (main, helper):
        p.parent.mkdir(parents=True)
        p.write_text("", "utf-8")
    if sys.platform == "darwin":
        assert harnesses.app_process(str(main), app)
        assert not harnesses.app_process(str(helper), app)
    assert not harnesses.app_process("", app)


def test_desktop_app_found_and_open(ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = tmp_path / "Codex.app"
    main = app / "Contents" / "MacOS" / "Codex"
    main.parent.mkdir(parents=True)
    main.write_text("", "utf-8")
    monkeypatch.setattr(harnesses, "app_roots", lambda names: [app] if "Codex" in names else [])
    monkeypatch.setattr(harnesses, "app_process", lambda exe, root: exe == str(main))
    monkeypatch.setattr(procs, "processes", lambda: [procs.Proc(7, "Codex", str(main), (str(main),))])
    tool = next(t for t in clis.check(ctx).data["tools"] if t["program"] == "codex")
    assert tool["installed"] and tool["app"] == str(app) and tool["app_open"]
    assert tool["running"] == 0  # the app is open; the codex command-line program is not running
    gemini = next(t for t in clis.check(ctx).data["tools"] if t["program"] == "gemini")
    assert not gemini["installed"] and not gemini["app_open"]  # positive control: others stay not found


def test_opencode_program_inside_the_app_or_from_its_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert harnesses.opencode_cli() is None  # nowhere: not found
    inside = tmp_path / "OpenCode.app" / "Contents" / "Resources" / "opencode-cli"
    inside.parent.mkdir(parents=True)
    inside.write_text("", "utf-8")
    monkeypatch.setattr(harnesses, "opencode_cli_candidates", lambda: [inside])
    assert harnesses.opencode_cli() == str(inside)
    monkeypatch.setattr(harnesses, "opencode_cli_candidates", lambda: [])
    service = tmp_path / "custom" / ("opencode.exe" if sys.platform == "win32" else "opencode")
    service.parent.mkdir()
    service.write_text("", "utf-8")
    os.chmod(service, 0o755)
    monkeypatch.setattr(procs, "processes", lambda: [procs.Proc(9, "opencode", str(service), ("serve",))])
    assert harnesses.opencode_cli() == str(service)

    def unreadable() -> list[procs.Proc]:
        raise OSError("denied")

    monkeypatch.setattr(procs, "processes", unreadable)
    assert harnesses.opencode_cli() is None  # the process list failing is not a crash
