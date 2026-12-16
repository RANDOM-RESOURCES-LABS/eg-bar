"""Settings window: start at login, what shows (one switch per item), the menu bar title, your own harnesses, model
providers and model names, paid balances, model servers, alert levels, how often each part is checked, the home
server. Plain words, standard buttons (Save / Cancel). Saved to config.toml
atomically."""

from __future__ import annotations

import ipaddress
import re
from copy import deepcopy
from dataclasses import fields
from decimal import Decimal, InvalidOperation
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from egbar import items, platform
from egbar.config import (
    BALANCE_KINDS,
    CHECK_FIELDS,
    SERVER_KINDS,
    SERVER_URL,
    TITLE_FIXED,
    Balance,
    Config,
    Harness,
    Provider,
    Server,
    check_value,
)
from egbar.model import ItemView
from egbar.ui.grid import Column, RowGrid

INTERVAL_NAMES = {
    "proxy_routes": "Proxy routes",
    "local_models": "Local model server",
    "forge": "Home server health",
    "usage_log": "Usage log on this computer",
    "claude_plan": "Claude plan",
    "claude_sessions": "Claude Code sessions",
    "opencode": "OpenCode",
    "opencode_usage": "OpenCode use today",
    "agent_deck": "Agent Deck",
    "clis": "Other harnesses",
    "balances": "Balances",
    "model_servers": "Model servers",
    "tailscale": "Tailscale",
    "update_check": "Update check",
}
FORGE_NAMES = {
    "name": "Name shown",
    "ssh_host": "ssh name",
    "lan_ip": "Home network address",
    "tailscale_ip": "Tailscale address",
    "mac": "Network card (MAC) for Wake-on-LAN",
    "broadcast": "Wake-on-LAN broadcast address",
    "proxy_tunnel": "Proxy tunnel (host:port)",
    "models_tunnel": "Local models tunnel (host:port)",
    "ctrl_url": "Control panel link",
    "cockpit_url": "Admin page link",
    "proxy_container": "AI proxy container (Docker)",
    "proxy_log": "Its usage log, inside the container",
    "proxy_dir": "Its compose folder (for the fix)",
    "panel_service": "Control panel service (systemd)",
    "panel_health": "Control panel health address",
    "backup_service": "Backup service (systemd)",
    "copy_service": "Backup copy service (systemd)",
}
FORGE_EXAMPLES = {  # neutral examples shown in the empty fields
    "name": "Home server",
    "ssh_host": "myserver",
    "lan_ip": "192.168.1.20",
    "tailscale_ip": "100.64.0.20",
    "mac": "02:11:22:33:44:55",
    "broadcast": "192.168.1.255",
    "proxy_tunnel": "127.0.0.1:14000",
    "models_tunnel": "127.0.0.1:18080",
    "ctrl_url": "https://myserver.example",
    "cockpit_url": "https://myserver.local:9090",
    "proxy_container": "ai-proxy",
    "proxy_log": "/data/usage.jsonl",
    "proxy_dir": "/opt/ai-proxy",
    "panel_service": "my-panel",
    "panel_health": "http://127.0.0.1:8080/health",
    "backup_service": "backup",
    "copy_service": "backup-copy",
}
HOSTPORT = re.compile(r"^[A-Za-z0-9.\-]+:\d{1,5}$")
MAC = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
SSH_NAME = re.compile(r"^[A-Za-z0-9._\-]+$")


def validate(cfg: Config) -> str:
    """Return a plain sentence for the first problem, or '' when everything is usable."""
    t = cfg.thresholds
    try:
        ram = Decimal(t.ram_low_gb)
        if not ram.is_finite() or ram < 0:
            raise InvalidOperation
    except InvalidOperation:
        return "Low memory must be a number of GB like 1.0."
    if t.plan_warn >= t.plan_bad:
        return "Claude plan: the amber level must be below the red level."
    programs: set[str] = set()
    for h in cfg.harnesses:
        if not h.name or len(h.name) > 40:
            return "Each of your harnesses needs a name of up to 40 letters."
        if not items.PROGRAM.match(h.program):
            return f"{h.name}: the program is the name you type to start it, like random (no spaces or slashes)."
        if h.program in programs:
            return f"The program {h.program} is listed twice under Your harnesses."
        programs.add(h.program)
    if problem := validate_lists(cfg):
        return problem
    f = cfg.forge  # every server field may stay empty (not used); a filled one must be usable
    if len(f.name.strip()) > 30:
        return "The server's name may be up to 30 letters."
    if f.ssh_host and not SSH_NAME.match(f.ssh_host):
        return "The ssh name may use letters, digits, dot, dash and underscore only."
    for name in ("lan_ip", "tailscale_ip", "broadcast"):
        try:
            if getattr(f, name):
                ipaddress.IPv4Address(getattr(f, name))
        except ValueError:
            return f"{FORGE_NAMES[name]} must be an address like 192.168.1.20, or empty."
    if f.mac and not MAC.match(f.mac):
        return "The network card address must look like 02:11:22:33:44:55, or be empty."
    for name in ("proxy_tunnel", "models_tunnel"):
        if getattr(f, name) and not HOSTPORT.match(getattr(f, name)):
            return f"{FORGE_NAMES[name]} must look like 127.0.0.1:14000, or be empty."
    for name in ("ctrl_url", "cockpit_url"):
        if getattr(f, name) and not getattr(f, name).startswith(("https://", "http://")):
            return f"{FORGE_NAMES[name]} must start with https://, or be empty."
    for name in CHECK_FIELDS:
        value = getattr(f, name)
        if value and not check_value(name, value):
            example = FORGE_EXAMPLES[name]
            return f"{FORGE_NAMES[name]}: use a plain name, path or address like {example}, or leave it empty."
    return ""


def _amount_ok(text: str) -> bool:
    try:
        d = Decimal(text)
    except InvalidOperation:
        return False
    return d.is_finite() and d >= 0


def validate_lists(cfg: Config) -> str:
    """Providers, model names, balances, model servers and the menu bar: the first problem, or ''."""
    ids: set[str] = set()
    for p in cfg.providers:
        if not items.PROVIDER_ID.match(p.id):
            return "Each provider needs its name as the usage log writes it, like nvidia_nim (no spaces)."
        if p.id in ids:
            return f"The provider {p.id} is listed twice."
        ids.add(p.id)
        if len(p.name) > 40 or len(p.short) > 12:
            return f"{p.id}: the name may be up to 40 letters and the menu bar label up to 12."
        if any(len(m) > 100 for m in p.match):
            return f"{p.id}: each model or alias fragment may be up to 100 letters."
    for frag, name in cfg.model_names.items():
        if not frag or not name or len(frag) > 100 or len(name) > 40:
            return "Each model name needs a part of the model id and a name of up to 40 letters."
    kinds: set[str] = set()
    for b in cfg.balances:
        if b.kind in kinds:
            return f"{BALANCE_KINDS[b.kind]} is listed twice under Balances."
        kinds.add(b.kind)
        if not _amount_ok(b.low):
            return f"{BALANCE_KINDS[b.kind]}: the low balance must be an amount like 0.50."
        if b.key_file and not Path(b.key_file).expanduser().is_file():
            return f"{BALANCE_KINDS[b.kind]}: the key file {b.key_file} was not found."
    urls: set[str] = set()
    for srv in cfg.servers:
        if not SERVER_URL.match(srv.url):
            return "Each model server needs an address like http://192.168.1.20:11434."
        if srv.url in urls:
            return f"The model server {srv.url} is listed twice."
        urls.add(srv.url)
        if len(srv.name) > 40:
            return "A model server's name may be up to 40 letters."
        if srv.key_file and not Path(srv.key_file).expanduser().is_file():
            return f"{srv.url}: the key file {srv.key_file} was not found."
    if len(cfg.title) > 4:
        return "The menu bar can show up to 4 things; untick some."
    return ""


def _split(text: str) -> list[str]:
    return [x.strip() for x in text.split(",") if x.strip()]


def item_rows(views: list[ItemView]) -> list[ItemView]:
    """Every item in section order; without a check yet, the built-in list (nothing found)."""
    if not views:
        views = [ItemView(i.key, i.name, i.section, i.about, False, False, False) for i in items.ITEMS]
    order = list(items.SECTIONS)
    return sorted(views, key=lambda v: order.index(v.section) if v.section in order else len(order))


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, views: list[ItemView] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("EG Bar settings")
        self.cfg = deepcopy(cfg)
        self.views = item_rows(views or [])
        self.result_cfg: Config | None = None
        self.autostart_changed: bool | None = None

        body = QWidget()
        v = QVBoxLayout(body)

        self.autostart = QCheckBox("Start EG Bar when I log in")
        try:
            self.autostart.setChecked(platform.autostart_enabled())
            note = platform.autostart_note()
        except Exception:
            note = "Start at login could not be read on this computer."
        self._autostart_initial = self.autostart.isChecked()
        v.addWidget(self.autostart)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            v.addWidget(n)

        g = QGroupBox("What shows")
        gl = QVBoxLayout(g)
        self.shows: dict[str, tuple[QCheckBox, bool]] = {}  # key -> (switch, shown when the window opened)
        section = ""
        for view in self.views:
            if view.section != section:
                section = view.section
                head = QLabel(items.SECTIONS.get(section, section))
                head.setStyleSheet("font-weight:600; margin-top:4px;")
                gl.addWidget(head)
            cb = QCheckBox(view.name if view.found else f"{view.name} (not found yet)")
            cb.setToolTip(view.about)
            cb.setChecked(view.shown)
            self.shows[view.key] = (cb, view.shown)
            gl.addWidget(cb)
        v.addWidget(g)

        g = QGroupBox("Menu bar")
        ml = QVBoxLayout(g)
        note = QLabel("What the menu bar title shows (up to 4). Providers and balances appear here once found.")
        note.setWordWrap(True)
        ml.addWidget(note)
        parts: dict[str, str] = dict(TITLE_FIXED)
        for view in self.views:
            if view.key.startswith((items.PROVIDER_PREFIX, items.BALANCE_PREFIX)):
                parts[view.key] = view.name
        for part in self.cfg.title:
            parts.setdefault(part, part)
        self.title_boxes: dict[str, QCheckBox] = {}
        for part, label in parts.items():
            cb = QCheckBox(label)
            cb.setChecked(part in self.cfg.title)
            self.title_boxes[part] = cb
            ml.addWidget(cb)
        v.addWidget(g)

        g = QGroupBox("Your harnesses")
        hl = QVBoxLayout(g)
        note = QLabel(
            "A harness of your own: its name and the program it runs as (what you type to start it, like random). "
            "EG Bar shows how many are running."
        )
        note.setWordWrap(True)
        hl.addWidget(note)
        self.harness_grid = RowGrid([Column("Name", "Random"), Column("Program", "random")], "Add harness")
        self.harness_rows = self.harness_grid.rows
        for h in self.cfg.harnesses:
            self._add_harness(h.name, h.program)
        hl.addWidget(self.harness_grid)
        v.addWidget(g)

        g = QGroupBox("Providers")
        pl = QVBoxLayout(g)
        seen = [
            vw.key.removeprefix(items.PROVIDER_PREFIX) for vw in self.views if vw.key.startswith(items.PROVIDER_PREFIX)
        ]
        note = QLabel(
            "Every provider in the proxy's usage log shows with its calls today. Add one here to name it, give it a "
            "menu bar label, count models for it (parts of the model or alias name, comma between, for calls the log "
            "does not name a provider for) or set its free caps."
            + (f" Seen so far: {', '.join(seen)}." if seen else "")
        )
        note.setWordWrap(True)
        pl.addWidget(note)
        self.provider_grid = RowGrid(
            [
                Column("Provider", "nvidia_nim", tip="As the usage log names it, or a name of your own"),
                Column("Name", "NVIDIA"),
                Column("Label", "NV", tip="Short label for the menu bar"),
                Column("Models", "nvidia/, mistralai/", tip="Parts of model or alias names counted for it"),
                Column("A minute", number=True, tip="Free calls a minute (none = no cap)"),
                Column("A month", number=True, tip="Calls a month (none = no cap)"),
            ],
            "Add provider",
        )
        for pr in self.cfg.providers:
            self.provider_grid.add_row([pr.id, pr.name, pr.short, ", ".join(pr.match), pr.per_minute, pr.per_month])
        pl.addWidget(self.provider_grid)
        note = QLabel("Model names: a part of a model id and the name to show for it (else the id is shown).")
        note.setWordWrap(True)
        pl.addWidget(note)
        self.names_grid = RowGrid(
            [Column("Part of the id", "nemotron-3.5-super"), Column("Name", "Nemotron Super")], "Add name"
        )
        for frag, name in self.cfg.model_names.items():
            self.names_grid.add_row([frag, name])
        pl.addWidget(self.names_grid)
        v.addWidget(g)

        g = QGroupBox("Balances")
        bl = QVBoxLayout(g)
        note = QLabel(
            "Paid balances read from the provider. A balance shows by itself once its key is in "
            "~/.config/egbar/keys/<provider>.key (e.g. deepseek.key), its usual environment variable or the "
            "keychain item <provider>-api-key. Add one here for another key file or alert level."
        )
        note.setWordWrap(True)
        bl.addWidget(note)
        self.balance_grid = RowGrid(
            [
                Column("Provider", choices=BALANCE_KINDS),
                Column("Name", "DeepSeek"),
                Column("Key file", "~/.config/egbar/keys/deepseek.key", tip="Empty = the usual places"),
                Column("Alert under", "0.50", tip="In the balance's currency"),
            ],
            "Add balance",
            choice_counts=True,
        )
        for b in self.cfg.balances:
            self.balance_grid.add_row([b.kind, b.name, b.key_file, b.low])
        bl.addWidget(self.balance_grid)
        v.addWidget(g)

        g = QGroupBox("Model servers")
        sl = QVBoxLayout(g)
        self.scan_local = QCheckBox(
            "Look for model servers on this computer (LiteLLM, Ollama, LM Studio, llama.cpp, vLLM at their usual ports)"
        )
        self.scan_local.setChecked(self.cfg.scan_local)
        sl.addWidget(self.scan_local)
        note = QLabel("Servers elsewhere (another computer, another port): add their address.")
        note.setWordWrap(True)
        sl.addWidget(note)
        self.server_grid = RowGrid(
            [
                Column("Name", "Ollama on the desk PC"),
                Column("Address", "http://192.168.1.20:11434"),
                Column("Kind", choices=SERVER_KINDS),
                Column("Key file", tip="Only for a server that wants a key to list its models"),
            ],
            "Add server",
        )
        for srv in self.cfg.servers:
            self.server_grid.add_row([srv.name, srv.url, srv.kind, srv.key_file])
        sl.addWidget(self.server_grid)
        v.addWidget(g)

        g = QGroupBox("Alert levels")
        fl = QFormLayout(g)
        t = self.cfg.thresholds
        self.plan_warn = self._spin(t.plan_warn, 1, 100, "%")
        fl.addRow("Claude plan amber from", self.plan_warn)
        self.plan_bad = self._spin(t.plan_bad, 1, 100, "%")
        fl.addRow("Claude plan red from", self.plan_bad)
        self.disk = self._spin(t.disk_bad, 1, 100, "%")
        fl.addRow("Server disk alert from", self.disk)
        self.ram = QLineEdit(t.ram_low_gb)
        fl.addRow("Server low memory under (GB)", self.ram)
        self.stale = self._spin(t.stale_after_s, 30, 3600, " s")
        fl.addRow("Data counts as old after", self.stale)
        v.addWidget(g)

        g = QGroupBox("How often (seconds)")
        fl = QFormLayout(g)
        self.intervals: dict[str, QSpinBox] = {}
        for f in fields(self.cfg.intervals):
            sb = self._spin(getattr(self.cfg.intervals, f.name), 5, 86400, " s")
            self.intervals[f.name] = sb
            fl.addRow(INTERVAL_NAMES.get(f.name, f.name), sb)
        v.addWidget(g)

        g = QGroupBox("Home server")
        fl = QFormLayout(g)
        note = QLabel(
            "Your home server. Leave these empty if you have none: its parts then stay out of sight. "
            "The last seven say what its health check looks at; an empty one is not checked."
        )
        note.setWordWrap(True)
        fl.addRow(note)
        self.forge: dict[str, QLineEdit] = {}
        for key, label in FORGE_NAMES.items():
            le = QLineEdit(getattr(self.cfg.forge, key))
            le.setPlaceholderText(FORGE_EXAMPLES[key])
            self.forge[key] = le
            fl.addRow(label, le)
        v.addWidget(g)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#e5352b;")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)
        outer.addWidget(self.error)
        outer.addWidget(buttons)
        self.resize(460, 640)

    def _add_harness(self, name: str, program: str) -> None:
        self.harness_grid.add_row([name, program])

    def _remove_harness(self, name_edit: QWidget) -> None:
        self.harness_grid.remove_row(name_edit)

    @staticmethod
    def _spin(value: int, lo: int, hi: int, suffix: str = "") -> QSpinBox:
        sb = QSpinBox()
        sb.setRange(lo, hi)
        sb.setValue(min(max(value, lo), hi))
        sb.setSuffix(suffix)
        return sb

    def collect(self) -> Config:
        c = deepcopy(self.cfg)
        for key, (cb, was) in self.shows.items():
            if key in c.show or cb.isChecked() != was:  # untouched new finds stay undecided: the Found card asks
                c.show[key] = cb.isChecked()
        c.harnesses = [Harness(str(n), str(p)) for n, p in self.harness_grid.values()]
        c.providers = [
            Provider(str(pid), str(name), str(short), _split(str(match)), int(minute), int(month))
            for pid, name, short, match, minute, month in self.provider_grid.values()
        ]
        c.model_names = {str(frag): str(name) for frag, name in self.names_grid.values()}
        c.balances = [
            Balance(str(kind), str(name), str(key), str(low) or "0.50")
            for kind, name, key, low in self.balance_grid.values()
        ]
        c.servers = [
            Server(str(name), str(url).rstrip("/"), str(kind), str(key))
            for name, url, kind, key in self.server_grid.values()
        ]
        c.scan_local = self.scan_local.isChecked()
        c.title = [part for part, cb in self.title_boxes.items() if cb.isChecked()]
        t = c.thresholds
        t.plan_warn = self.plan_warn.value()
        t.plan_bad = self.plan_bad.value()
        t.disk_bad = self.disk.value()
        t.ram_low_gb = self.ram.text().strip()
        t.stale_after_s = self.stale.value()
        for key, sb in self.intervals.items():
            setattr(c.intervals, key, sb.value())
        for key, le in self.forge.items():
            setattr(c.forge, key, le.text().strip())
        return c

    def _save(self) -> None:
        c = self.collect()
        problem = validate(c)
        if problem:
            self.error.setText(problem)
            return
        self.result_cfg = c
        if self.autostart.isChecked() != self._autostart_initial:
            self.autostart_changed = self.autostart.isChecked()
        self.accept()
