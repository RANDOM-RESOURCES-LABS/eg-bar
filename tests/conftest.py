"""Shared test setup: every test runs with its own app folder, its own fake home and fake command-line tools, so
nothing touches the real ~/.claude, ~/.litellm, Keychain, a home server or the network."""

from __future__ import annotations

import os
import stat
import sys
import textwrap
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from egbar import harnesses, procs, secrets
from egbar.config import Config
from egbar.model import SourceResult
from egbar.sources import Context
from egbar.state import State

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("EGBAR_HOME", str(tmp_path / "app"))
    monkeypatch.setenv("EGBAR_USER_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(procs, "_extra_dirs", lambda: [])  # never find the real opencode / agent-deck / ssh
    # never this computer's own apps, processes, keychain or tool settings
    monkeypatch.setattr(procs, "processes", lambda: [])
    monkeypatch.setattr(harnesses, "claude_app_candidates", lambda: [])
    monkeypatch.setattr(harnesses, "opencode_app_candidates", lambda: [])
    monkeypatch.setattr(harnesses, "opencode_cli_candidates", lambda: [])
    monkeypatch.setattr(harnesses, "app_roots", lambda names: [])
    monkeypatch.setattr(secrets, "from_keyring", lambda service: None)
    for env in ("CLAUDE_CONFIG_DIR", "KIMI_CODE_HOME", "CODEX_HOME", "DEEPSEEK_API_KEY", "MOONSHOT_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("NPM_CONFIG_PREFIX", str(tmp_path / "npm"))
    return tmp_path


@pytest.fixture
def home(isolated: Path) -> Path:
    return isolated / "home"


ToolMaker = Callable[[str, str], Path]


@pytest.fixture
def make_tool(isolated: Path) -> ToolMaker:
    """make_tool("opencode", python_body) puts a fake tool on PATH. The body sees `args` (list of argv[1:])."""

    def make(name: str, body: str) -> Path:
        bin_dir = isolated / "bin"
        script = bin_dir / f"{name}_impl.py"
        script.write_text("import sys, json, time, os\nargs = sys.argv[1:]\n" + textwrap.dedent(body), encoding="utf-8")
        if sys.platform == "win32":
            tool = bin_dir / f"{name}.cmd"
            tool.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
        else:
            tool = bin_dir / name
            tool.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
            tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
        return tool

    return make


def forge_cfg() -> Config:
    """A config with a home server set up, using documentation addresses (RFC 5737 / CGNAT / locally administered MAC),
    never real ones: the shipped defaults are empty."""
    cfg = Config()
    f = cfg.forge
    f.name = "Test server"
    f.ssh_host = "forge-test"
    f.lan_ip = "192.0.2.10"
    f.tailscale_ip = "100.64.0.10"
    f.mac = "02:00:00:00:00:01"
    f.broadcast = "192.0.2.255"
    f.proxy_tunnel = "127.0.0.1:14000"
    f.models_tunnel = "127.0.0.1:18080"
    f.ctrl_url = "https://ctrl.example"
    f.cockpit_url = "https://cockpit.example:9090"
    f.proxy_container = "proxy-test"
    f.proxy_log = "/data/usage.jsonl"
    f.proxy_dir = "/srv/proxy"
    f.panel_service = "panel-test"
    f.panel_health = "http://127.0.0.1:9000/health"
    f.backup_service = "backup-test"
    f.copy_service = "copy-test"
    return cfg


@pytest.fixture
def cfg() -> Config:
    return forge_cfg()


@pytest.fixture
def state(isolated: Path) -> State:
    return State()


@pytest.fixture
def ctx(cfg: Config, state: State) -> Context:
    return Context(cfg, state)


def ok(name: str, **data: object) -> SourceResult:
    return SourceResult(name, ok=True, data=dict(data), checked_at=time.time())


def forge_info(**over: object) -> dict[str, object]:
    info: dict[str, object] = {
        "proxy": "healthy",
        "restarts": 0,
        "ctrl": "active",
        "backup": "success",
        "backup_at": "2026-12-10T03:07",
        "mirror": "success",
        "disk": 22,
        "ram_gb": "5.0",
        "running": 12,
        "month": {"cohere\trerank-v5\tcohere-rerank": 2},
    }
    info.update(over)
    return info


def balance(kind: str, amount: str, currency: str = "USD", low: str = "0.50", **over: object) -> dict[str, object]:
    """One answered balance, as the balances source returns it."""
    from decimal import Decimal

    from egbar.config import BALANCE_KINDS
    from egbar.sources.balances import top_up_url

    b: dict[str, object] = {
        "kind": kind,
        "name": BALANCE_KINDS[kind],
        "low": Decimal(low),
        "top_up": top_up_url(kind),
        "ok": True,
        "error": "",
        "balance": Decimal(amount),
        "currency": currency,
        "spent": Decimal("0"),
        "named": False,
    }
    b.update(over)
    return b


def healthy_results(now: float | None = None) -> dict[str, SourceResult]:
    """Every source answering normally: the positive control for the rules tests."""
    now = time.time() if now is None else now
    route = {"up": True, "ms": 12, "error": ""}
    return {
        "proxy_routes": ok(
            "proxy_routes",
            routes=[{"name": "tunnel", "addr": "127.0.0.1:14000", **route}],
            using="tunnel",
        ),
        "local_models": ok(
            "local_models", routes=[{"name": "tunnel", "addr": "127.0.0.1:18080", **route}], using="tunnel"
        ),
        "forge": ok("forge", info=forge_info(), rows=[], rows_at=None),
        "usage_log": ok("usage_log", rows=[], present=True),
        "claude_plan": ok("claude_plan", plan={"five_hour": 30, "seven_day": 50}, age=120.0),
        "claude_sessions": ok("claude_sessions", sessions=[], installed=True),
        "opencode": ok("opencode", installed=True, running=True, url="http://127.0.0.1:1", sessions=[]),
        "opencode_usage": ok("opencode_usage", installed=False),
        "agent_deck": ok("agent_deck", installed=False),
        "balances": ok("balances", balances=[balance("deepseek", "4.53")]),
        "model_servers": ok("model_servers", servers=[]),
        "tailscale": ok("tailscale", state="on", address="100.101.1.2"),
        "update_check": ok("update_check", latest=None, newer=False, current="2.0.0"),
    }


def all_text(status: object) -> str:
    """Everything a status would show or print, for 'never contains' checks."""
    import json

    from egbar.cli import _default

    return json.dumps(status.to_json(), default=_default)  # type: ignore[attr-defined]


__all__ = ["FIXTURES", "all_text", "balance", "forge_info", "healthy_results", "ok", "os"]
