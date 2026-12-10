"""Settings in a versioned config.toml (atomic write, defaults for anything missing) and the per-OS paths."""

from __future__ import annotations

import logging
import os
import sys
import tomllib
from dataclasses import asdict, dataclass, field, fields
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import tomli_w

log = logging.getLogger(__name__)

CONFIG_VERSION = 1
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
class Sections:
    proxies: bool = True
    usage: bool = True
    harnesses: bool = True
    forge: bool = True
    this_computer: bool = True
    events: bool = True


@dataclass
class Forge:
    ssh_host: str = "eg-forge"
    lan_ip: str = "192.168.1.20"
    tailscale_ip: str = "100.64.0.10"
    mac: str = "02:11:22:33:44:55"
    broadcast: str = "192.168.1.255"
    proxy_tunnel: str = "127.0.0.1:14000"
    models_tunnel: str = "127.0.0.1:18080"
    ctrl_url: str = "https://eg-forge.tailnet-name.ts.net"
    cockpit_url: str = "https://eg-forge.local:9090"


@dataclass
class Config:
    version: int = CONFIG_VERSION
    intervals: Intervals = field(default_factory=Intervals)
    thresholds: Thresholds = field(default_factory=Thresholds)
    sections: Sections = field(default_factory=Sections)
    forge: Forge = field(default_factory=Forge)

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
    """Bring an older config up to CONFIG_VERSION. Version 0 (no version key) used flat [routes] for the tunnels."""
    version = raw.get("version", 0)
    if not isinstance(version, int) or version < 1:
        routes = raw.pop("routes", {})
        forge = raw.setdefault("forge", {})
        if isinstance(routes, dict) and isinstance(forge, dict):
            for old, new in (("proxy_tunnel", "proxy_tunnel"), ("local_tunnel", "models_tunnel")):
                if old in routes:
                    forge.setdefault(new, routes[old])
    raw["version"] = CONFIG_VERSION
    return raw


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
        sections=_fill(Sections, raw.get("sections")),
        forge=_fill(Forge, raw.get("forge")),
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
