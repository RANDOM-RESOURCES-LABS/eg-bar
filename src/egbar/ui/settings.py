"""Settings window: start at login, what shows (one switch per item), your own harnesses, alert levels, how often
each part is checked, the home server's address. Plain words, standard buttons (Save / Cancel). Saved to config.toml
atomically."""

from __future__ import annotations

import ipaddress
import re
from copy import deepcopy
from dataclasses import fields
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from egbar import items, platform
from egbar.config import CHECK_FIELDS, Config, Harness, check_value
from egbar.model import ItemView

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
    "deepseek": "DeepSeek balance",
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
        low = Decimal(t.deepseek_low)
        if not low.is_finite() or low < 0:
            raise InvalidOperation
    except InvalidOperation:
        return "DeepSeek low balance must be an amount like 0.50."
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

        g = QGroupBox("Your harnesses")
        hl = QVBoxLayout(g)
        note = QLabel(
            "A harness of your own: its name and the program it runs as (what you type to start it, like random). "
            "EG Bar shows how many are running."
        )
        note.setWordWrap(True)
        hl.addWidget(note)
        self.harness_grid = QGridLayout()
        self.harness_grid.addWidget(QLabel("Name"), 0, 0)
        self.harness_grid.addWidget(QLabel("Program"), 0, 1)
        hl.addLayout(self.harness_grid)
        self.harness_rows: list[tuple[QLineEdit, QLineEdit, QPushButton]] = []
        self._grid_row = 0
        for h in self.cfg.harnesses:
            self._add_harness(h.name, h.program)
        add = QPushButton("Add harness")
        add.clicked.connect(lambda: self._add_harness("", ""))
        hl.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(g)

        g = QGroupBox("Alert levels")
        fl = QFormLayout(g)
        t = self.cfg.thresholds
        self.deepseek_low = QLineEdit(t.deepseek_low)
        fl.addRow("DeepSeek low balance (USD)", self.deepseek_low)
        self.nvidia = self._spin(t.nvidia_rpm, 1, 1000)
        fl.addRow("NVIDIA calls a minute (free cap)", self.nvidia)
        self.plan_warn = self._spin(t.plan_warn, 1, 100, "%")
        fl.addRow("Claude plan amber from", self.plan_warn)
        self.plan_bad = self._spin(t.plan_bad, 1, 100, "%")
        fl.addRow("Claude plan red from", self.plan_bad)
        self.disk = self._spin(t.disk_bad, 1, 100, "%")
        fl.addRow("Server disk alert from", self.disk)
        self.ram = QLineEdit(t.ram_low_gb)
        fl.addRow("Server low memory under (GB)", self.ram)
        self.cohere = self._spin(t.cohere_month, 1, 1_000_000)
        fl.addRow("Cohere calls a month", self.cohere)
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
        self._grid_row += 1  # grid rows are never reused, so a removed row leaves no clash
        row = self._grid_row
        n, p = QLineEdit(name), QLineEdit(program)
        n.setPlaceholderText("Random")
        p.setPlaceholderText("random")
        remove = QPushButton("Remove")
        self.harness_rows.append((n, p, remove))
        remove.clicked.connect(lambda: self._remove_harness(n))
        self.harness_grid.addWidget(n, row, 0)
        self.harness_grid.addWidget(p, row, 1)
        self.harness_grid.addWidget(remove, row, 2)

    def _remove_harness(self, name_edit: QLineEdit) -> None:
        for row in self.harness_rows:
            if row[0] is name_edit:
                for w in row:
                    w.hide()
                    w.deleteLater()
                self.harness_rows.remove(row)
                return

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
        c.harnesses = [
            Harness(n.text().strip(), p.text().strip())
            for n, p, _ in self.harness_rows
            if n.text().strip() or p.text().strip()
        ]
        t = c.thresholds
        t.deepseek_low = self.deepseek_low.text().strip()
        t.nvidia_rpm = self.nvidia.value()
        t.plan_warn = self.plan_warn.value()
        t.plan_bad = self.plan_bad.value()
        t.disk_bad = self.disk.value()
        t.ram_low_gb = self.ram.text().strip()
        t.cohere_month = self.cohere.value()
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
