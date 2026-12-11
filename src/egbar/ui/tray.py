"""Tray backends with one interface.

- macOS: a pyobjc NSStatusItem (variable length: the green EG/ box, or an SF Symbol when something needs you or
  the data is old, + title text, e.g. "C 30% · NV 120"). Qt's
  QSystemTrayIcon squashes a wide icon to ~38 px on macOS, so it cannot show the text. Qt runs the Cocoa event loop,
  so the status item lives happily inside it.
- Windows / Linux: QSystemTrayIcon with the logo, its square in the state colour (blue / amber / red / grey when
  stale); the title text goes in the tooltip."""

from __future__ import annotations

import sys
import time
from typing import Any

from PySide6.QtCore import QObject, QPoint, QRect, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from egbar.platform import cocoa
from egbar.ui import logo

MENU_BAR_PT = 16  # the mark's size in the macOS menu bar (points)


def icon_state(level: str, stale: bool) -> str:
    if stale:
        return "stale"
    return "bad" if level == "bad" else "warn" if level == "warn" else "normal"


def draw_icon(state: str, size: int = 64) -> QPixmap:
    return QPixmap.fromImage(logo.icon(size, state, tray=True))


def tray_icon(state: str) -> QIcon:
    ic = QIcon()
    for size in (16, 24, 32, 48, 64):
        ic.addPixmap(draw_icon(state, size))
    return ic


class Tray(QObject):
    clicked = Signal(QRect)  # left click: open the panel at this icon rectangle (global coordinates)
    menu_requested = Signal(QPoint)  # right click

    def set_state(self, title: str, level: str, stale: bool) -> None:
        raise NotImplementedError

    def anchor(self) -> QRect:
        raise NotImplementedError

    def show_message(self, title: str, body: str) -> None:
        """Notification through the tray (Windows / Linux)."""

    def hide(self) -> None:
        """Remove the icon (on Quit)."""


class QtTray(Tray):
    def __init__(self, menu: QMenu) -> None:
        super().__init__()
        self.icon = QSystemTrayIcon()
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        self._state = ""
        self.set_state("EG", "good", False)
        self.icon.show()

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.clicked.emit(self.anchor())

    def anchor(self) -> QRect:
        g = self.icon.geometry()
        if g.isValid() and not g.isEmpty():
            return g
        pos = QCursor.pos()  # some Linux trays report no geometry: use the mouse position
        return QRect(pos.x() - 8, pos.y() - 8, 16, 16)

    def set_state(self, title: str, level: str, stale: bool) -> None:
        st = icon_state(level, stale)
        if st != self._state:
            self.icon.setIcon(tray_icon(st))
            self._state = st
        self.icon.setToolTip(f"EG Bar: {title}" + (" (older data)" if stale else ""))

    def show_message(self, title: str, body: str) -> None:
        self.icon.showMessage(title, body, QSystemTrayIcon.MessageIcon.Warning, 8000)

    def hide(self) -> None:
        self.icon.hide()


class MacTray(Tray):
    """NSStatusItem with an SF Symbol template image and the title text next to it."""

    def __init__(self) -> None:
        super().__init__()
        ak = cocoa.appkit()
        app = ak.NSApplication.sharedApplication()
        app.setActivationPolicy_(ak.NSApplicationActivationPolicyAccessory)  # no Dock icon
        self._item = ak.NSStatusBar.systemStatusBar().statusItemWithLength_(ak.NSVariableStatusItemLength)
        self._target = _target_class().alloc().init()
        self._target.callback = self._on_click
        button = self._item.button()
        button.setImagePosition_(ak.NSImageLeft)
        button.setTarget_(self._target)
        button.setAction_("clicked:")
        button.sendActionOn_(ak.NSEventMaskLeftMouseUp | ak.NSEventMaskRightMouseUp)
        self._key = ("", "", False)
        self._logo_img: Any = None
        self.set_state("EG", "good", False)

    def _on_click(self, right: bool) -> None:
        if right:
            a = self.anchor()
            self.menu_requested.emit(QPoint(a.left(), a.bottom() + 4))
        else:
            self.clicked.emit(self.anchor())

    def anchor(self) -> QRect:
        ak = cocoa.appkit()

        win = self._item.button().window()
        if win is None:
            pos = QCursor.pos()
            return QRect(pos.x() - 10, 0, 20, 24)
        f = win.frame()
        top = ak.NSScreen.screens()[0].frame().size.height  # Cocoa counts y from the bottom of the main screen
        rect = QRect(int(f.origin.x), int(top - f.origin.y - f.size.height), int(f.size.width), int(f.size.height))
        if QGuiApplication.screenAt(rect.center()) is None:  # a full menu bar hides the item off screen
            pos = QCursor.pos()
            return QRect(pos.x() - rect.width() // 2, max(0, pos.y() - 12), rect.width(), 24)
        return rect

    def set_state(self, title: str, level: str, stale: bool) -> None:
        key = (title, level, stale)
        if key == self._key:
            return
        self._key = key
        ak = cocoa.appkit()

        symbol = "clock.badge.exclamationmark" if stale else "exclamationmark.triangle.fill" if level == "bad" else ""
        img = ak.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, "EG Bar") if symbol else None
        if img is not None:
            img.setTemplate_(True)  # the symbols follow the bar's colour; the logo keeps its green
        else:
            img = self._logo()
        button = self._item.button()
        button.setImage_(img)
        red = level == "bad" and not stale
        button.setContentTintColor_(ak.NSColor.systemRedColor() if red else None)
        if red:
            attrs = {
                ak.NSFontAttributeName: ak.NSFont.menuBarFontOfSize_(0),
                ak.NSForegroundColorAttributeName: ak.NSColor.systemRedColor(),
            }
            button.setAttributedTitle_(ak.NSAttributedString.alloc().initWithString_attributes_(f" {title}", attrs))
        else:
            # a plain title follows the menu bar (white on a dark bar, black on a light one); an attributed
            # string without a colour is always black, which is what showed on the dark bar
            button.setTitle_(f" {title}")
        button.setToolTip_(f"EG Bar: {title}" + (" (older data)" if stale else ""))

    def _logo(self) -> Any:
        """The green EG/ box as a menu bar image, 2x pixels for Retina."""
        if self._logo_img is None:
            ak, fd = cocoa.appkit(), cocoa.foundation()
            png = logo.png_bytes(logo.icon(MENU_BAR_PT * 2, tray=True))
            img = ak.NSImage.alloc().initWithData_(fd.NSData.dataWithBytes_length_(png, len(png)))
            if img is not None:
                img.setSize_((MENU_BAR_PT, MENU_BAR_PT))
                img.setAccessibilityDescription_("EG Bar")
            self._logo_img = img
        return self._logo_img

    def hide(self) -> None:
        ak = cocoa.appkit()

        ak.NSStatusBar.systemStatusBar().removeStatusItem_(self._item)


_TARGET: Any = None


def _target_class() -> Any:
    """The Objective-C click target, defined once per process (the class name must be unique in the runtime)."""
    global _TARGET
    if _TARGET is not None:
        return _TARGET
    ak = cocoa.appkit()
    fd = cocoa.foundation()

    class EGBarStatusTarget(fd.NSObject):
        callback = None

        def clicked_(self, sender):
            ev = ak.NSApp.currentEvent()
            right = ev is not None and (
                ev.type() == ak.NSEventTypeRightMouseUp or bool(ev.modifierFlags() & ak.NSEventModifierFlagControl)
            )
            if self.callback is not None:
                self.callback(right)

    _TARGET = EGBarStatusTarget
    return _TARGET


def make_tray(menu: QMenu) -> Tray | None:
    """The right backend for this OS; None when there is no tray at all (some Linux desktops)."""
    if sys.platform == "darwin":
        try:
            return MacTray()
        except Exception:  # pyobjc missing in an odd build: fall back to Qt's icon (no title text)
            pass
    if QtTray.available():
        return QtTray(menu)
    return None


class ClickGuard:
    """A click on the icon while the panel is open first closes the popup (Qt sees an outside click); without this
    the same click would open it again at once."""

    def __init__(self) -> None:
        self.hidden_at = 0.0

    def panel_hidden(self) -> None:
        self.hidden_at = time.monotonic()

    def should_open(self) -> bool:
        return time.monotonic() - self.hidden_at > 0.3
