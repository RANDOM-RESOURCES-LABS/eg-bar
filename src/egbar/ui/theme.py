"""Colours for light and dark (system-like), and whether the system is dark right now."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication


@dataclass(frozen=True)
class Theme:
    dark: bool
    bg: str
    text: str
    secondary: str
    tertiary: str
    good: str
    warn: str
    bad: str
    best: str
    hover: str
    problem_bg: str
    divider: str
    button_bg: str
    card: str
    track: str
    good_bg: str
    warn_bg: str

    def level(self, level: str) -> str:
        return {
            "good": self.good,
            "warn": self.warn,
            "bad": self.bad,
            "best": self.best,
            "quiet": self.secondary,
        }.get(level, self.text)


LIGHT = Theme(
    dark=False,
    bg="#efeff2",
    text="#1d1d1f",
    secondary="#6e6e73",
    tertiary="#aeaeb2",
    good="#28a745",
    warn="#e08600",
    bad="#e5352b",
    best="#0a6cff",
    hover="rgba(0,0,0,0.06)",
    problem_bg="rgba(229,53,43,0.10)",
    divider="rgba(0,0,0,0.12)",
    button_bg="rgba(0,0,0,0.06)",
    card="#ffffff",
    track="rgba(0,0,0,0.08)",
    good_bg="rgba(40,167,69,0.14)",
    warn_bg="rgba(224,134,0,0.16)",
)
DARK = Theme(
    dark=True,
    bg="#1c1c1e",
    text="#f5f5f7",
    secondary="#98989d",
    tertiary="#636366",
    good="#30d158",
    warn="#ff9f0a",
    bad="#ff453a",
    best="#409cff",
    hover="rgba(255,255,255,0.08)",
    problem_bg="rgba(255,69,58,0.16)",
    divider="rgba(255,255,255,0.14)",
    button_bg="rgba(255,255,255,0.09)",
    card="#2c2c2e",
    track="rgba(255,255,255,0.12)",
    good_bg="rgba(48,209,88,0.18)",
    warn_bg="rgba(255,159,10,0.20)",
)


def system_dark() -> bool:
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def current(force_dark: bool | None = None) -> Theme:
    dark = system_dark() if force_dark is None else force_dark
    return DARK if dark else LIGHT
