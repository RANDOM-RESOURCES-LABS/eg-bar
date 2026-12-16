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

from egbar.items import ITEMS, PROGRAM, PROVIDER_ID, is_known

log = logging.getLogger(__name__)

CONFIG_VERSION = 3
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
    balances: int = 900
    model_servers: int = 30
    tailscale: int = 30
    update_check: int = 21600


@dataclass
class Thresholds:
    plan_warn: int = 60
    plan_bad: int = 85
    disk_bad: int = 85
    ram_low_gb: str = "1.0"
    stale_after_s: int = 180

    def ram_low_dec(self) -> Decimal:
        return _dec(self.ram_low_gb, Decimal("1.0"))


@dataclass
class Provider:
    """What the owner says about one model provider seen in the proxy's usage log. Every field is optional: a
    provider shows with its calls today without any of this. `id` is the provider as the log names it (LiteLLM's
    provider name, e.g. nvidia_nim) or a name of the owner's own used with `match`."""

    id: str = ""
    name: str = ""  # shown name; empty = a readable form of the id
    short: str = ""  # menu bar label when Settings puts it in the menu bar; empty = the name
    match: list[str] = field(default_factory=list)  # model or alias fragments counted as this provider
    per_minute: int = 0  # its free cap a minute (0 = none): a meter and an alert near it
    per_month: int = 0  # its cap a month (0 = none)
    low_left: int = 100  # requests left today (from the provider's rate-limit headers) under which it is low
    note: str = ""  # shown under the line, e.g. where its limits are published


BALANCE_KINDS = {  # kind -> shown name; each has a balance API EG Bar knows (sources/balances.py)
    "deepseek": "DeepSeek",
    "moonshot": "Moonshot (Kimi)",
    "moonshot_cn": "Moonshot China",
    "openrouter": "OpenRouter",
}


@dataclass
class Balance:
    """A paid balance read from the provider. The key comes from `key_file` when set, else from where keys usually
    are (EG Bar's own key folder, the provider's environment variable, Keychain / Credential Manager)."""

    kind: str = ""
    name: str = ""
    key_file: str = ""
    low: str = "0.50"  # in the balance's currency, kept as text so it stays an exact Decimal

    def low_dec(self) -> Decimal:
        return _dec(self.low, Decimal("0.50"))


SERVER_KINDS = {  # kind -> shown name (sources/model_servers.py knows how to read each)
    "auto": "Find out",
    "litellm": "LiteLLM",
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
    "llamacpp": "llama.cpp",
    "vllm": "vLLM",
    "openai": "OpenAI-style server",
}


@dataclass
class Server:
    """A model server the owner names (any address). Servers on this computer at their usual ports are found
    without this (`scan_local`)."""

    name: str = ""
    url: str = ""  # http(s)://host:port
    kind: str = "auto"
    key_file: str = ""  # only for a server that wants a key to list its models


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


TITLE_DEFAULT = ("claude_plan", "calls")
TITLE_FIXED = {"claude_plan": "Claude plan (C 45%)", "calls": "Calls today through the proxy (AI 120)"}


def title_part_ok(part: object) -> bool:
    if not isinstance(part, str):
        return False
    return part in TITLE_FIXED or (part.startswith(("provider:", "balance:")) and is_known(part))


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
    providers: list[Provider] = field(default_factory=list)
    balances: list[Balance] = field(default_factory=list)
    servers: list[Server] = field(default_factory=list)
    scan_local: bool = True  # look for model servers on this computer at their usual ports
    model_names: dict[str, str] = field(default_factory=dict)  # model id fragment -> name shown
    title: list[str] = field(default_factory=lambda: list(TITLE_DEFAULT))  # what the menu bar shows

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
            if sections.get("usage") is False:  # version 2's usage items, made generic by _to_v3
                for key in ("deepseek", *V2_PROVIDERS):
                    show.setdefault(key, False)
    if not isinstance(version, int) or version < 3:
        _to_v3(raw)
    raw["version"] = CONFIG_VERSION
    return raw


# Version 2 had these providers and the DeepSeek balance built in. Their switches and limits move to the generic
# ones, so an older config shows the same things. Only what the old config had switched on is carried over.
V2_PROVIDERS = {
    "nvidia": "nvidia_nim",
    "groq": "groq",
    "cerebras": "cerebras",
    "gemini": "gemini",
    "cohere": "cohere",
    "cloudflare": "cloudflare",
}


def _to_v3(raw: dict[str, Any]) -> None:
    show = raw.get("show")
    show = show if isinstance(show, dict) else {}
    th = raw.get("thresholds")
    th = th if isinstance(th, dict) else {}
    for old, pid in V2_PROVIDERS.items():
        if old in show:
            show.setdefault(f"provider:{pid}", show.pop(old))
    providers = raw.setdefault("providers", [])
    if isinstance(providers, list):
        have = {p.get("id") for p in providers if isinstance(p, dict)}
        rpm, month = th.pop("nvidia_rpm", None), th.pop("cohere_month", None)
        if show.get("provider:nvidia_nim") and "nvidia_nim" not in have and isinstance(rpm, int):
            # v2 counted calls without a provider field as NVIDIA when the model id started with nvidia/
            providers.append(
                {"id": "nvidia_nim", "name": "NVIDIA", "short": "NV", "match": ["nvidia/"], "per_minute": rpm}
            )
        if show.get("provider:cohere") and "cohere" not in have and isinstance(month, int):
            providers.append({"id": "cohere", "name": "Cohere", "per_month": month})
        if "provider:cloudflare" in show and "cloudflare" not in have:
            providers.append({"id": "cloudflare", "name": "Cloudflare", "match": ["@cf/", "cf-embed"]})
    if "deepseek" in show:
        show.setdefault("balance:deepseek", show.pop("deepseek"))
    low = th.pop("deepseek_low", None)
    balances = raw.setdefault("balances", [])
    has_ds = isinstance(balances, list) and any(isinstance(b, dict) and b.get("kind") == "deepseek" for b in balances)
    if isinstance(balances, list) and "balance:deepseek" in show and isinstance(low, str) and not has_ds:
        balances.append({"kind": "deepseek", "low": low})
    iv = raw.get("intervals")
    if isinstance(iv, dict) and "deepseek" in iv:
        iv.setdefault("balances", iv.pop("deepseek"))
    raw["show"] = show


def _show(raw: Any) -> dict[str, bool]:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        if is_known(k) and isinstance(v, bool):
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


def _text(v: Any, limit: int) -> str | None:
    return v.strip() if isinstance(v, str) and len(v.strip()) <= limit else None


def _count(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 10_000_000 else None


def _providers(raw: Any) -> list[Provider]:
    out: list[Provider] = []
    seen = set()
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            continue
        pid = p["id"].strip()
        if not PROVIDER_ID.match(pid) or pid in seen:
            log.warning("config: provider %r left out (bad or repeated id)", pid)
            continue
        prov = Provider(pid)
        for key, limit in (("name", 40), ("short", 12), ("note", 200)):
            t = _text(p.get(key), limit)
            if t is not None:
                setattr(prov, key, t)
        for key in ("per_minute", "per_month", "low_left"):
            n = _count(p.get(key))
            if n is not None:
                setattr(prov, key, n)
        m = p.get("match")
        if isinstance(m, list):
            prov.match = [x.strip() for x in m if isinstance(x, str) and 0 < len(x.strip()) <= 100][:50]
        seen.add(pid)
        out.append(prov)
    return out


def _balances(raw: Any) -> list[Balance]:
    out: list[Balance] = []
    seen = set()
    for b in raw if isinstance(raw, list) else []:
        if not isinstance(b, dict) or b.get("kind") not in BALANCE_KINDS or b["kind"] in seen:
            continue
        bal = Balance(b["kind"])
        for key, limit in (("name", 40), ("key_file", 400), ("low", 20)):
            t = _text(b.get(key), limit)
            if t is not None:
                setattr(bal, key, t)
        if _dec(bal.low, Decimal("-1")) < 0:
            bal.low = "0.50"
        seen.add(bal.kind)
        out.append(bal)
    return out


SERVER_URL = re.compile(r"^https?://[A-Za-z0-9.\-]+(:[0-9]{1,5})?/?$")


def _servers(raw: Any) -> list[Server]:
    out: list[Server] = []
    seen = set()
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        url = _text(s.get("url"), 200) or ""
        if not SERVER_URL.match(url) or url in seen:
            continue
        srv = Server(url=url.rstrip("/"))
        kind = s.get("kind")
        srv.kind = kind if kind in SERVER_KINDS else "auto"
        srv.name = _text(s.get("name"), 40) or ""
        srv.key_file = _text(s.get("key_file"), 400) or ""
        seen.add(url)
        out.append(srv)
    return out


def _model_names(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {
        k.strip(): v.strip()
        for k, v in raw.items()
        if isinstance(k, str) and isinstance(v, str) and 0 < len(k.strip()) <= 100 and 0 < len(v.strip()) <= 40
    }


def _title(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return list(TITLE_DEFAULT)
    return list(dict.fromkeys(p for p in raw if title_part_ok(p)))[:4]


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
        providers=_providers(raw.get("providers")),
        balances=_balances(raw.get("balances")),
        servers=_servers(raw.get("servers")),
        scan_local=raw.get("scan_local") is not False,
        model_names=_model_names(raw.get("model_names")),
        title=_title(raw.get("title")),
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
