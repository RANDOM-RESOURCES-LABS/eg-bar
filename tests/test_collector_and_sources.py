"""Collector (hangs, overlap, crashes), HTTP probes, sessions, forge parsing, secrets never leaking."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from egbar import procs
from egbar.collector import Collector
from egbar.config import Balance, Config
from egbar.model import SourceResult
from egbar.sources import Context, Source, all_sources, balances, claude_sessions, forge_ssh, http
from egbar.state import State
from tests.conftest import ToolMaker, all_text

# ---------- collector ----------


def fast(ctx: Context) -> SourceResult:
    return SourceResult("fast", ok=True, data={"x": 1})


def test_one_hung_source_does_not_hold_the_others(state: State) -> None:
    gate = threading.Event()

    def hang(ctx: Context) -> SourceResult:
        gate.wait(10)
        return SourceResult("proxy_routes", ok=True, data={"routes": [], "using": None})

    srcs = [
        Source("proxy_routes", 0.5, hang),
        Source("claude_plan", 2, lambda c: SourceResult("claude_plan", True, {"plan": {}, "age": None})),
    ]
    c = Collector(Config(), state, sources=srcs)
    t0 = time.monotonic()
    status = c.refresh(force=True)
    assert status is not None and time.monotonic() - t0 < 3
    assert c.results["proxy_routes"].error == "took longer than 0.5 s"
    assert c.results["claude_plan"].ok
    # still running: not started again
    c.refresh(force=True)
    gate.set()
    time.sleep(0.3)
    assert c.results["proxy_routes"].ok  # its late answer is kept
    c.shutdown()


def test_refreshes_never_overlap(state: State) -> None:
    started = threading.Event()
    gate = threading.Event()

    def slow(ctx: Context) -> SourceResult:
        started.set()
        gate.wait(5)
        return SourceResult("claude_plan", ok=True, data={"plan": {}, "age": None})

    c = Collector(Config(), state, sources=[Source("claude_plan", 5, slow)])
    out: list[object] = []
    th = threading.Thread(target=lambda: out.append(c.refresh(force=True)))
    th.start()
    started.wait(5)
    assert c.refresh(force=True) is None  # second refresh refused while the first runs
    gate.set()
    th.join(5)
    assert out and out[0] is not None
    c.shutdown()


def test_crashing_source_becomes_unknown(state: State) -> None:
    def boom(ctx: Context) -> SourceResult:
        raise KeyError("x")

    c = Collector(Config(), state, sources=[Source("tailscale", 2, boom)])
    status = c.refresh(force=True)
    assert c.results["tailscale"].error == "check failed (KeyError)"
    assert status is not None and "Tailscale: unknown (check failed (KeyError))" in all_text(status)
    c.shutdown()


def test_interval_respected(state: State) -> None:
    calls: list[int] = []

    def counted(ctx: Context) -> SourceResult:
        calls.append(1)
        return SourceResult("tailscale", ok=True, data={"state": "off"})

    c = Collector(Config(), state, sources=[Source("tailscale", 2, counted)])
    c.refresh()
    c.refresh()
    assert len(calls) == 1  # 30 s interval not reached
    c.refresh(force=True)
    assert len(calls) == 2
    c.shutdown()


def test_every_source_has_an_interval() -> None:
    cfg = Config()
    for s in all_sources():
        assert s.interval(cfg) > 0


# ---------- HTTP probes ----------


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.startswith("/slow"):
            time.sleep(2)
        code = 500 if self.path.startswith("/fail") else 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server() -> object:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield srv
    srv.shutdown()


def test_probe_up_down_slow_500_mixed(server: ThreadingHTTPServer) -> None:
    port = server.server_address[1]
    up = http.probe(f"http://127.0.0.1:{port}/health", 2)
    assert up["up"] and isinstance(up["ms"], int)
    assert http.probe(f"http://127.0.0.1:{port}/fail", 2)["error"] == "answered 500"
    assert http.probe(f"http://127.0.0.1:{port}/slow", 0.5)["error"] == "no answer in 0.5 s"
    with __import__("socket").socket() as s:
        s.bind(("127.0.0.1", 0))
        dead = s.getsockname()[1]
    refused = http.probe(f"http://127.0.0.1:{dead}/", 1)
    # Windows retries a refused localhost connect for ~2 s, so there it ends as a timeout; both mean "down, no answer"
    expected = {"connection refused or no route"} | ({"no answer in 1 s"} if sys.platform == "win32" else set())
    assert not refused["up"] and refused["error"] in expected
    res = http.probe_all([("a", f"127.0.0.1:{dead}"), ("b", f"127.0.0.1:{port}")], "/health", 1)
    assert [r["up"] for r in res] == [False, True]


# ---------- Claude sessions ----------


def test_claude_sessions_live_dead_and_reused(home: Path, ctx: Context) -> None:
    d = home / ".claude" / "sessions"
    d.mkdir(parents=True)
    me = os.getpid()
    now_ms = int(time.time() * 1000)
    (d / f"{me}.json").write_text(
        json.dumps(
            {
                "pid": me,
                "name": "live",
                "status": "busy",
                "startedAt": now_ms,
                "entrypoint": "claude-desktop",
                "cwd": "/x",
            }
        ),
        "utf-8",
    )
    (d / "999999.json").write_text(json.dumps({"pid": 999999, "name": "dead", "startedAt": now_ms}), "utf-8")
    (d / "reused.json").write_text(json.dumps({"pid": me, "name": "reused", "startedAt": 1000}), "utf-8")
    (d / f"{me}.secret.key").write_text("never read", "utf-8")
    (d / "bad.json").write_text("{", "utf-8")
    r = claude_sessions.check(ctx)
    assert [s["name"] for s in r.data["sessions"]] == ["live"]
    assert r.data["sessions"][0]["desktop"] is True


# ---------- home server probe ----------

GOOD = (
    '{"proxy":"healthy","restarts":0,"ctrl":"active","backup":"success","backup_at":"2026-12-10T03:07",'
    '"mirror":"success","disk":22,"ram_gb":5.0,"running":12,"month":{"cohere\\trerank-v5\\t":2}}\n---\n'
    '{"ts": 1, "model": "x", "ok": true}\n'
)


def test_forge_parse() -> None:
    info, log = forge_ssh.parse(GOOD)
    assert info is not None and info["ram_gb"] == "5.0" and "model" in log
    assert info["month"] == {"cohere\trerank-v5\t": 2}
    assert forge_ssh.parse("garbage")[0] is None
    assert forge_ssh.parse('{"proxy": 1}\n---\n')[0] is None  # wrong type refused


def test_forge_check_with_fake_ssh(ctx: Context, make_tool: ToolMaker, isolated: Path) -> None:
    (isolated / "good.txt").write_text(GOOD, "utf-8")
    make_tool("ssh", f"sys.stdout.write(open({str(isolated / 'good.txt')!r}).read())")
    r = forge_ssh.check(ctx)
    assert r.ok and r.data["info"]["proxy"] == "healthy" and len(r.data["rows"]) == 1
    # later failure falls back to the cached server log
    make_tool("ssh", "sys.stderr.write('ssh: Could not resolve hostname forge-test: nodename'); sys.exit(255)")
    r = forge_ssh.check(ctx)
    assert not r.ok and r.error == "ssh to forge-test is not set up on this computer"
    assert len(r.data["rows"]) == 1 and r.data["rows_at"]
    make_tool("ssh", "sys.stderr.write('Connection timed out during banner exchange'); sys.exit(255)")
    assert forge_ssh.check(ctx).error == "Test server did not answer ssh in time (busy or off)"
    make_tool("ssh", "print('nothing useful')")
    assert forge_ssh.check(ctx).error == "Test server answered with something unexpected"


def test_ssh_missing(ctx: Context) -> None:
    assert forge_ssh.check(ctx).error == "ssh is not installed on this computer"


# ---------- secrets ----------

KEY = "sk-dummy-key-0123456789abcdef"


def test_balance_key_missing_says_where(ctx: Context) -> None:
    ctx.config.balances = [Balance("deepseek")]
    r = balances.check(ctx)
    b = r.data["balances"][0]
    assert r.ok and not b["ok"] and b["key_missing"] and "key missing" in b["error"] and "deepseek.key" in b["error"]


def test_no_named_balance_and_no_key_means_none(ctx: Context) -> None:
    assert balances.check(ctx).data["balances"] == []  # nothing about any provider is assumed


REAL_CLIENT = httpx.Client  # kept before any test swaps it, so a second _mock still wraps the real one


def _mock(monkeypatch: pytest.MonkeyPatch, handler) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        balances.httpx, "Client", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw)
    )


@pytest.mark.parametrize(
    ("kind", "body", "expect", "currency", "where"),
    [
        ("deepseek", {"balance_infos": [{"currency": "USD", "total_balance": "3.21"}]}, "3.21", "USD", "keys"),
        ("deepseek", {"balance_infos": [{"currency": "CNY", "total_balance": "20.50"}]}, "20.50", "CNY", "old"),
        ("moonshot", {"data": {"available_balance": 7.5, "voucher_balance": 0}}, "7.5", "USD", "env"),
        ("moonshot_cn", {"data": {"available_balance": -1.25}}, "-1.25", "CNY", "keys"),
        ("openrouter", {"data": {"total_credits": 10.5, "total_usage": 2.25}}, "8.25", "USD", "keys"),
    ],
)
def test_each_balance_kind_found_by_its_key_and_read_exactly(
    home: Path,
    ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    body: dict[str, object],
    expect: str,
    currency: str,
    where: str,
) -> None:
    if where == "keys":
        p = home / ".config" / "egbar" / "keys" / f"{kind}.key"
    else:
        p = home / ".config" / "opencode" / "deepseek.key"
    if where == "env":
        monkeypatch.setenv("MOONSHOT_API_KEY", KEY)
    else:
        p.parent.mkdir(parents=True)
        p.write_text(KEY + "\n", "utf-8")
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        assert request.headers["authorization"] == f"Bearer {KEY}"
        return httpx.Response(200, json=body)

    _mock(monkeypatch, handler)
    (b,) = balances.check(ctx).data["balances"]
    assert b["ok"], b["error"]
    assert b["kind"] == kind and str(b["balance"]) == expect and b["currency"] == currency
    host = {
        "deepseek": "deepseek.com",
        "moonshot": "moonshot.ai",
        "moonshot_cn": "moonshot.cn",
        "openrouter": "openrouter.ai",
    }
    assert hosts == [("api." if kind != "openrouter" else "") + host[kind]]  # one key, one provider: never both
    assert b["top_up"].startswith("https://")


def test_balance_refused_and_unreachable_are_plain(home: Path, ctx: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    key = home / "k.key"
    key.write_text(KEY, "utf-8")
    ctx.config.balances = [Balance("openrouter", key_file=str(key))]
    _mock(monkeypatch, lambda request: httpx.Response(403))
    (b,) = balances.check(ctx).data["balances"]
    assert not b["ok"] and "management key" in b["error"]
    _mock(monkeypatch, lambda request: (_ for _ in ()).throw(httpx.ConnectError("boom")))
    (b,) = balances.check(ctx).data["balances"]
    assert b["error"] == "could not reach OpenRouter"
    _mock(monkeypatch, lambda request: httpx.Response(200, json={"data": {"total_credits": 1.0}}))
    (b,) = balances.check(ctx).data["balances"]
    assert "cannot use" in b["error"]


def test_balance_key_never_leaks(
    home: Path, ctx: Context, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    p = home / ".config" / "opencode" / "deepseek.key"
    p.parent.mkdir(parents=True)
    p.write_text(KEY + "\n", "utf-8")
    seen: dict[str, str] = {}
    argvs: list[list[str]] = []
    real_run = procs.subprocess.run

    def spy_run(argv, *a, **kw):
        argvs.append([str(x) for x in argv])
        return real_run(argv, *a, **kw)

    monkeypatch.setattr(procs.subprocess, "run", spy_run)

    def transport(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"balance_infos": [{"currency": "USD", "total_balance": "3.21"}]})

    _mock(monkeypatch, transport)
    caplog.set_level(logging.DEBUG)
    r = balances.check(ctx)
    assert r.ok and str(r.data["balances"][0]["balance"]) == "3.21"
    assert seen["auth"] == f"Bearer {KEY}"  # positive control: the key really was used

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"boom {request.url}")

    _mock(monkeypatch, failing)
    bad = balances.check(ctx)
    assert not bad.data["balances"][0]["ok"]

    c = Collector(Config(), State(), sources=[s for s in all_sources() if s.name in ("balances", "claude_plan")])
    status = c.refresh(force=True)
    c.shutdown()
    blob = all_text(status) + repr(r) + repr(bad) + caplog.text
    assert KEY not in blob
    assert all(KEY not in " ".join(a) for a in argvs)
