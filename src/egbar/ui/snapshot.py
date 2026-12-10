"""`egbar --snapshot out.png [--dark]`: draw the panel with live data to a PNG (for checking the UI)."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from egbar.model import Status
from egbar.ui.panel import Panel


def render(status: Status | None, dark: bool, path: str, scale: float = 2.0) -> bool:
    """Draw at `scale` (2 = Retina-sharp) into a PNG."""
    panel = Panel(popup=False, force_dark=dark)
    panel.set_status(status, stale=False, busy=False)
    panel.ensurePolished()
    size = panel.size()
    pixmap = QPixmap(int(size.width() * scale), int(size.height() * scale))
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    panel.render(pixmap)
    return pixmap.save(path, "PNG")


def write_snapshot(path: str, dark: bool, status: Status | None) -> int:
    _app = QApplication.instance() or QApplication(sys.argv[:1])
    if not render(status, dark, path):
        print(f"Could not write {path}", file=sys.stderr)
        return 1
    print(path)
    return 0
