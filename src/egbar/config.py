"""Settings in a versioned config.toml (atomic write, defaults for anything missing) and the per-OS paths."""

from __future__ import annotations

import logging
import os
import re
import sys
import tomllib
from dataclasses import asdict, dataclass, field, fields
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import tomli_w

from egbar.items import BY_KEY, CLI_PREFIX, ITEMS, PROGRAM

log = logging.getLogger(__name__)

CONFIG_VERSION = 2
REPO = "RANDOM-RESOURCES-LABS/eg-bar"


def app_dir() -> Path:
    """Where EG Bar keeps its own config and state. EGBAR_HOME overrides (tests, portable runs)."""
    if env := os.environ.get("EGBAR_HOME"):
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "EG Bar"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "EG Bar"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "egbar"


def home() -> Path:
    """The user's home; the tools' own files (~/.claude, ~/.litellm, ~/.config/opencode) live under it on every OS."""
    if env := os.environ.get("EGBAR_USER_HOME"):
        return Path(env)
    return Path.home()


@dataclass
class Intervals:
    """Seconds between checks for each source."""

    proxy_routes: int = 30
    local_models: int = 60
    forge: int = 60
    usage_log: int = 60
    claude_plan: int = 60
    claude_sessions: int = 10
    opencode: int = 15
    opencode_usage: int = 300
    agent_deck: int = 15
    clis: int = 15
    deepseek: int = 900
    tailscale: int = 30
    update_check: int = 21600


@dataclass
class Thresholds:
    deepseek_low: str = "0.50"  # USD, kept as text so it stays an exact Decimal
    nvidia_rpm: int = 40
    plan_warn: int = 60
    plan_bad: int = 85
    disk_bad: int = 85
    ram_low_gb: str = "1.0"
    cohere_month: int = 1000
    stale_after_s: int = 180

    def deepseek_low_dec(self) -> Decimal:
        return _dec(self.deepseek_low, Decimal("0.50"))

    def ram_low_dec(self) -> Decimal:
        return _dec(self.ram_low_gb, Decimal("1.0"))


@dataclass
class Harness:
    """A harness of the owner's own, watched by its program name (e.g. a CLI called `random`)."""

    name: str = ""
    program: str = ""


@dataclass
class Forge:
    """The home server (the key `forge` is kept for older config files). Empty until set in Settings: nothing
    personal is built into the app, and every server part (proxy routes, local models, health, wake) stays out of
    sight until its address is there. `name` is what the screens call it."""

    name: str = "Home server"
    ssh_host: str = ""
    lan_ip: str = ""
    tailscale_ip: str = ""
    mac: str = ""
    broadcast: str = ""
    proxy_tunnel: str = ""
    models_tunnel: str = ""
    ctrl_url: str = ""
    cockpit_url: str = ""
    # What the health check looks at on the server; each empty one is simply not checked.
    proxy_container: str = ""  # Docker container of the AI proxy (health, restarts, usage log)
    proxy_log: str = ""  # its usage log, a path inside that container
    proxy_dir: str = ""  # its compose folder, only for the restart command shown in a fix
    panel_service: str = ""  # systemd service of a control panel
    panel_health: str = ""  # an address on the server that answers when the panel is fine
    backup_service: str = ""  # systemd service that makes backups
    copy_service: str = ""  # systemd service that copies the backups elsewhere


SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@:-]{0,99}$")  # container / service names
SAFE_PATH = re.compile(r"^/[A-Za-z0-9/_.-]{1,200}$")
SAFE_URL = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9/_.~%?=&-]*)?$")
CHECK_FIELDS = {  # Forge field -> the pattern a value must match to be sent to the server
    "proxy_container": SAFE_NAME,
    "proxy_log": SAFE_PATH,
    "proxy_dir": SAFE_PATH,
    "panel_service": SAFE_NAME,
    "panel_health": SAFE_URL,
    "backup_service": SAFE_NAME,
    "copy_service": SAFE_NAME,
}


def check_value(field_name: str, value: str) -> str:
    """The value when it is empty or safe to put in the server check, else '' (never sent)."""
    pattern = CHECK_FIELDS[field_name]
    return value if value and pattern.match(value) else ""


def server_name(cfg: Config) -> str:
    return cfg.forge.name.strip() or "Home server"


@dataclass
class Config:
    version: int = CONFIG_VERSION
    intervals: Intervals = field(default_factory=Intervals)
    thresholds: Thresholds = field(default_factory=Thresholds)
    forge: Forge = field(default_factory=Forge)
    setup_done: bool = False  # the first-start setup was saved
    show: dict[str, bool] = field(default_factory=dict)  # item key -> shown; no entry = not decided yet
    harnesses: list[Harness] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return app_dir() / "config.toml"


def _dec(text: str, default: Decimal) -> Decimal:
    try:
        d = Decimal(text)
    except (InvalidOperation, TypeError, ValueError):
        return default
    return d if d.is_finite() and d >= 0 else default


def _fill(cls: type, raw: Any) -> Any:
    """Build a dataclass from a dict, keeping only known keys of the right type; anything else gets its default."""
    obj = cls()
    if not isinstance(raw, dict):
        return obj
    for f in fields(cls):
        if f.name not in raw:
            continue
        default = getattr(obj, f.name)
        value = raw[f.name]
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, int):
            ok = isinstance(value, int) and not isinstance(value, bool) and value > 0
        elif isinstance(default, str):
            ok = isinstance(value, str)
        else:
            ok = False
        if ok:
            setattr(obj, f.name, value)
        else:
            log.warning("config: %s has a bad value, using the default", f.name)
    return obj


def migrate(raw: dict[str, Any]) -> dict[str, Any]:
    """Bring an older config up to CONFIG_VERSION. Version 0 (no version key) used flat [routes] for the tunnels;
    version 1 had a switch per section, now a switch per item: a section that was off turns its items off."""
    version = raw.get("version", 0)
    if not isinstance(version, int) or version < 1:
        routes = raw.pop("routes", {})
        forge = raw.setdefault("forge", {})
        if isinstance(routes, dict) and isinstance(forge, dict):
            for old, new in (("proxy_tunnel", "proxy_tunnel"), ("local_tunnel", "models_tunnel")):
                if old in routes:
                    forge.setdefault(new, routes[old])
    if not isinstance(version, int) or version < 2:
        sections = raw.pop("sections", {})
        show = raw.setdefault("show", {})
        if isinstance(sections, dict) and isinstance(show, dict):
            for item in ITEMS:
                if sections.get(item.section) is False:
                    show.setdefault(item.key, False)
    raw["version"] = CONFIG_VERSION
    return raw


def _show(raw: Any) -> dict[str, bool]:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        known = k in BY_KEY or (isinstance(k, str) and k.startswith(CLI_PREFIX) and PROGRAM.match(k[len(CLI_PREFIX) :]))
        if known and isinstance(v, bool):
            out[k] = v
        else:
            log.warning("config: show.%s is not a known item or not true/false; left out", k)
    return out


def _harnesses(raw: Any) -> list[Harness]:
    out: list[Harness] = []
    seen = set()
    for h in raw if isinstance(raw, list) else []:
        name = h.get("name") if isinstance(h, dict) else None
        program = h.get("program") if isinstance(h, dict) else None
        if not (isinstance(name, str) and isinstance(program, str)):
            continue
        name, program = name.strip(), program.strip()
        if name and len(name) <= 40 and PROGRAM.match(program) and program not in seen:
            seen.add(program)
            out.append(Harness(name, program))
    return out


def load(path: Path | None = None) -> tuple[Config, str]:
    """Return (config, warning). A missing file gives defaults; a broken one gives defaults and a warning."""
    path = path or app_dir() / "config.toml"
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config(), ""
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return Config(), f"Settings file {path} could not be read; using the defaults."
    raw = migrate(raw)
    cfg = Config(
        intervals=_fill(Intervals, raw.get("intervals")),
        thresholds=_fill(Thresholds, raw.get("thresholds")),
        forge=_fill(Forge, raw.get("forge")),
        setup_done=raw.get("setup_done") is True,
        show=_show(raw.get("show")),
        harnesses=_harnesses(raw.get("harnesses")),
    )
    return cfg, ""


def save(cfg: Config, path: Path | None = None) -> None:
    """Write atomically: a crash mid-write leaves the old file, never half a file."""
    path = path or app_dir() / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    data = asdict(cfg)
    data["version"] = CONFIG_VERSION
    tmp.write_text(tomli_w.dumps(data), encoding="utf-8")
    os.replace(tmp, path)
