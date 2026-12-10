"""Settings window: start at login, how often each part is checked, alert levels, parts shown, EG-FORGE address.
Plain words, standard buttons (Save / Cancel). Saved to config.toml atomically."""

from __future__ import annotations

import ipaddress
import re
from copy import deepcopy
from dataclasses import fields
from decimal import Decimal, InvalidOperation

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from egbar import platform
from egbar.config import Config

INTERVAL_NAMES = {
    "proxy_routes": "Proxy routes",
    "local_models": "Local model server",
    "forge": "EG-FORGE health",
    "usage_log": "Usage log on this computer",
    "claude_plan": "Claude plan",
    "claude_sessions": "Claude Code sessions",
    "opencode": "OpenCode",
    "opencode_usage": "OpenCode use today",
    "agent_deck": "Agent Deck",
    "deepseek": "DeepSeek balance",
    "tailscale": "Tailscale",
    "update_check": "Update check",
}
SECTION_NAMES = {
    "proxies": "Proxies",
    "usage": "Usage",
    "harnesses": "Harnesses",
    "forge": "EG-FORGE",
    "this_computer": "This computer",
    "events": "Recent events",
}
FORGE_NAMES = {
    "ssh_host": "ssh name",
    "lan_ip": "Home network address",
    "tailscale_ip": "Tailscale address",
    "mac": "Network card (MAC) for Wake-on-LAN",
    "broadcast": "Wake-on-LAN broadcast address",
    "proxy_tunnel": "Proxy tunnel (host:port)",
    "models_tunnel": "Local models tunnel (host:port)",
    "ctrl_url": "EG CTRL link",
    "cockpit_url": "Cockpit link",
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
    f = cfg.forge
    if not SSH_NAME.match(f.ssh_host):
        return "The ssh name may use letters, digits, dot, dash and underscore only."
    for name in ("lan_ip", "tailscale_ip", "broadcast"):
        try:
            ipaddress.IPv4Address(getattr(f, name))
        except ValueError:
            return f"{FORGE_NAMES[name]} must be an address like 192.168.1.20."
    if not MAC.match(f.mac):
        return "The network card address must look like 02:11:22:33:44:55."
    for name in ("proxy_tunnel", "models_tunnel"):
        if not HOSTPORT.match(getattr(f, name)):
            return f"{FORGE_NAMES[name]} must look like 127.0.0.1:14000."
    for name in ("ctrl_url", "cockpit_url"):
        if not getattr(f, name).startswith(("https://", "http://")):
            return f"{FORGE_NAMES[name]} must start with https://"
    return ""


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("EG Bar settings")
        self.cfg = deepcopy(cfg)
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

        g = QGroupBox("Parts shown")
        gl = QHBoxLayout(g)
        self.sections: dict[str, QCheckBox] = {}
        col = QVBoxLayout()
        for i, (key, label) in enumerate(SECTION_NAMES.items()):
            cb = QCheckBox(label)
            cb.setChecked(getattr(self.cfg.sections, key))
            self.sections[key] = cb
            col.addWidget(cb)
            if i == 2:
                gl.addLayout(col)
                col = QVBoxLayout()
        gl.addLayout(col)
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
        fl.addRow("EG-FORGE disk alert from", self.disk)
        self.ram = QLineEdit(t.ram_low_gb)
        fl.addRow("EG-FORGE low memory under (GB)", self.ram)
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

        g = QGroupBox("EG-FORGE")
        fl = QFormLayout(g)
        self.forge: dict[str, QLineEdit] = {}
        for key, label in FORGE_NAMES.items():
            le = QLineEdit(getattr(self.cfg.forge, key))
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

    @staticmethod
    def _spin(value: int, lo: int, hi: int, suffix: str = "") -> QSpinBox:
        sb = QSpinBox()
        sb.setRange(lo, hi)
        sb.setValue(min(max(value, lo), hi))
        sb.setSuffix(suffix)
        return sb

    def collect(self) -> Config:
        c = deepcopy(self.cfg)
        for key, cb in self.sections.items():
            setattr(c.sections, key, cb.isChecked())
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
