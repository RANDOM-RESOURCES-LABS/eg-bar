"""Sources that run the owner's tools: recorded JSON, not installed, broken output, hung commands."""

from __future__ import annotations

import json
import time
from pathlib import Path

import psutil
import pytest

from egbar import procs
from egbar.sources import Context, agent_deck, opencode, opencode_usage
from tests.conftest import FIXTURES, ToolMaker


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_tools_not_installed_are_quiet(ctx: Context) -> None:
    assert opencode.check(ctx).data == {"cli": "", "app": "", "installed": False, "running": False}
    assert opencode_usage.check(ctx).data == {"installed": False}
    assert agent_deck.check(ctx).data == {"installed": False}


def test_opencode_usage_from_recorded_stats(ctx: Context, make_tool: ToolMaker, isolated: Path) -> None:
    (isolated / "stats.json").write_text(fixture("opencode_stats.json"), encoding="utf-8")
    make_tool("opencode", f"print(open({str(isolated / 'stats.json')!r}).read())")
    r = opencode_usage.check(ctx)
    assert r.ok, r.error
    from decimal import Decimal

    assert r.data["cost"] == Decimal("0.0115783") and type(r.data["cost"]) is Decimal
    assert r.data["sessions"] == 3 and r.data["in"] == 72420
    assert r.data["models"][0]["id"] == "deepseek-v4.1-flash-free"
    assert all(m["cost"] is None or type(m["cost"]) is Decimal for m in r.data["models"])


def test_opencode_usage_unreadable(ctx: Context, make_tool: ToolMaker) -> None:
    make_tool("opencode", "print('<<not json>>')")
    r = opencode_usage.check(ctx)
    assert not r.ok and r.error == "OpenCode stats gave unreadable output"


def test_opencode_service_and_sessions(ctx: Context, make_tool: ToolMaker, isolated: Path) -> None:
    now_ms = int(time.time() * 1000)
    (isolated / "sessions.json").write_text(fixture("opencode_sessions.json").replace("NOWMS", str(now_ms)), "utf-8")
    make_tool(
        "opencode",
        f"""
        if args[:2] == ["service", "status"]:
            print("http://127.0.0.1:49374")
        elif args == ["api", "GET", "/api/session/active"]:
            print(json.dumps({{"data": {{"ses_active1": {{"type": "busy"}}}}}}))
        elif args == ["api", "GET", "/api/session"]:
            print(open({str(isolated / "sessions.json")!r}).read())
        else:
            sys.exit(2)
        """,
    )
    r = opencode.check(ctx)
    assert r.ok and r.data["running"] and r.data["url"] == "http://127.0.0.1:49374"
    ids = [s["id"] for s in r.data["sessions"]]
    assert ids == ["ses_active1", "ses_today"]  # active first, today's next, last week's dropped
    assert r.data["sessions"][0]["active"] is True


def test_opencode_service_not_running(ctx: Context, make_tool: ToolMaker) -> None:
    make_tool("opencode", "print('service is not running'); sys.exit(1)")
    r = opencode.check(ctx)
    assert r.ok and r.data["installed"] and not r.data["running"] and r.data["sessions"] == []
    # Windows: shutil.which adds the extension as PATHEXT spells it (`.CMD`); file names there ignore case
    assert r.data["cli"].lower().endswith(("opencode", "opencode.cmd"))


def test_agent_deck_from_recorded_json(ctx: Context, make_tool: ToolMaker, isolated: Path) -> None:
    (isolated / "st.json").write_text(fixture("agent_deck_status.json"), "utf-8")
    (isolated / "ls.json").write_text(fixture("agent_deck_list.json"), "utf-8")
    make_tool(
        "agent-deck",
        f"print(open({str(isolated / 'st.json')!r} if args[0] == 'status' else {str(isolated / 'ls.json')!r}).read())",
    )
    r = agent_deck.check(ctx)
    assert r.ok, r.error
    assert r.data["counts"] == {"running": 1, "waiting": 1, "idle": 0, "error": 1, "stopped": 0}
    assert [s["status"] for s in r.data["sessions"]] == ["running", "waiting", "error"]  # archived left out
    assert "zz-archived" not in [s["id"] for s in r.data["sessions"]]


def test_agent_deck_garbage(ctx: Context, make_tool: ToolMaker) -> None:
    make_tool("agent-deck", "print('{oops')")
    r = agent_deck.check(ctx)
    assert not r.ok and r.error == "Agent Deck gave unreadable output"


def test_hung_command_is_killed_at_its_timeout(make_tool: ToolMaker, isolated: Path) -> None:
    pidfile = isolated / "pid"
    make_tool("sleepy", f"open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)")
    t0 = time.monotonic()
    with pytest.raises(procs.ToolTimeout):
        procs.run(["sleepy"], timeout=2)
    assert time.monotonic() - t0 < 10
    deadline = time.monotonic() + 5
    pid = int(pidfile.read_text())
    while time.monotonic() < deadline and psutil.pid_exists(pid):
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        time.sleep(0.1)
    alive = psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    assert not alive  # the tool and its wrapper's child are both gone


def test_secret_goes_in_on_stdin_not_argv(make_tool: ToolMaker, isolated: Path) -> None:
    out = isolated / "seen.json"
    make_tool("echoer", f"json.dump({{'argv': sys.argv, 'stdin': sys.stdin.read()}}, open({str(out)!r}, 'w'))")
    procs.run(["echoer", "--flag"], timeout=10, stdin="sk-dummy-secret")
    seen = json.loads(out.read_text())
    assert seen["stdin"] == "sk-dummy-secret"
    assert all("sk-dummy" not in a for a in seen["argv"])
