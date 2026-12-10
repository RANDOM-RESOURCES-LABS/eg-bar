"""The panel under the menu bar / tray icon: old EG Bar layout plus Proxies and Harnesses.

Header + Refresh; Needs you (fix with Copy or Open, Wake EG-FORGE when it is off); sections of LineRows; recent
events (folded); quick actions; footer with Updated time, Settings and Quit. Text only (no rich text from data)."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QHideEvent, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from egbar.model import Action, Status
from egbar.ui import theme as themes
from egbar.ui.rows import LineRow

WIDTH = 380


def _divider(t: themes.Theme) -> QFrame:
    d = QFrame()
    d.setFixedHeight(1)
    d.setStyleSheet(f"background:{t.divider}; border:none;")
    return d


def _label(text: str, css: str, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setStyleSheet(css)
    lab.setWordWrap(wrap)
    return lab


class Panel(QWidget):
    refresh_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()
    wake_requested = Signal()
    action_requested = Signal(object)  # Action
    copy_requested = Signal(str)
    hidden = Signal()

    def __init__(self, popup: bool = True, force_dark: bool | None = None) -> None:
        flags = Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint if popup else Qt.WindowType.Widget
        super().__init__(None, flags)
        self.popup = popup
        self.force_dark = force_dark
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(WIDTH)
        self.status: Status | None = None
        self.stale = False
        self.busy = False
        self.error = ""
        self.opened: set[str] = set()
        self.events_open = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QFrame.Shape.NoFrame)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if not popup:  # snapshot: the whole panel is drawn, nothing to scroll
            self.scroller.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroller)
        self.content: QWidget | None = None
        self.rebuild()

    # ---- state in ----
    def set_status(self, status: Status | None, stale: bool, busy: bool, error: str = "") -> None:
        self.status, self.stale, self.busy, self.error = status, stale, busy, error
        self.rebuild()

    def set_busy(self, busy: bool) -> None:
        if busy != self.busy:
            self.busy = busy
            self.rebuild()

    # ---- drawing ----
    def theme(self) -> themes.Theme:
        return themes.current(self.force_dark)

    def rebuild(self) -> None:
        t = self.theme()
        self.setStyleSheet(
            f"#panel {{ background:{t.bg}; border:1px solid {t.divider}; border-radius:10px; }}"
            f"QScrollArea, QScrollArea > QWidget > QWidget {{ background:{t.bg}; }}"
            f"QLabel {{ color:{t.text}; }}"
            f"QPushButton {{ color:{t.text}; background:{t.button_bg}; border:none; "
            "border-radius:5px; padding:3px 9px; }"
            f"QPushButton:hover {{ background:{t.hover}; }}"
            f"QPushButton#link {{ color:{t.best}; background:transparent; padding:0 2px; }}"
            f"QPushButton#link:hover {{ text-decoration:underline; }}"
            f"QPushButton#plain {{ background:transparent; padding:2px 4px; }}"
            f"QMenu {{ background:{t.bg}; color:{t.text}; }}"
        )
        content = QWidget()
        content.setObjectName("content")
        v = QVBoxLayout(content)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(10)
        self._header(v, t)
        s = self.status
        if self.error:
            v.addWidget(_label(self.error, f"color:{t.bad};", wrap=True))
        if self.stale and s is not None:
            when = time.strftime("%H:%M", time.localtime(s.ts))
            v.addWidget(_label(f"Last good check {when}; showing older data", f"color:{t.warn}; font-size:11px;"))
        if s is None:
            if not self.error:
                v.addWidget(_label("Checking…", f"color:{t.secondary};"))
        else:
            if s.problems:
                v.addWidget(self._needs_you(s, t))
            for sec in s.sections:
                v.addWidget(self._section(sec.title, sec.lines, t))
            if s.events:
                v.addWidget(self._events(s, t))
            v.addWidget(_divider(t))
            v.addLayout(self._quick(s, t))
            if s.update is not None:
                v.addWidget(self._update_row(s.update, t))
        v.addWidget(_divider(t))
        v.addLayout(self._footer(t))
        v.addStretch(1)
        if self.stale and s is not None:
            content.setStyleSheet(f"#content QLabel {{ color:{t.secondary}; }}")
        pos = self.scroller.verticalScrollBar().value()
        self.scroller.setWidget(content)
        self.content = content
        self._fit()
        self.scroller.verticalScrollBar().setValue(pos)

    def _fit(self) -> None:
        assert self.content is not None
        self.content.adjustSize()
        want = self.content.sizeHint().height() + 2
        if self.popup:
            screen = self.screen() or QGuiApplication.primaryScreen()
            limit = screen.availableGeometry().height() - 40 if screen else 800
            want = min(want, limit)
        self.setFixedHeight(want)

    def _header(self, v: QVBoxLayout, t: themes.Theme) -> None:
        h = QHBoxLayout()
        title = _label("EG Bar", "font-weight:600; font-size:14px;")
        h.addWidget(title)
        h.addStretch(1)
        if self.busy:
            h.addWidget(_label("Checking…", f"color:{t.secondary}; font-size:11px;"))
        b = QPushButton("Refresh")
        b.setObjectName("plain")
        b.setEnabled(not self.busy)
        b.clicked.connect(self.refresh_requested.emit)
        h.addWidget(b)
        v.addLayout(h)

    def _needs_you(self, s: Status, t: themes.Theme) -> QWidget:
        box = QFrame()
        box.setObjectName("needs")
        box.setStyleSheet(f"#needs {{ background:{t.problem_bg}; border-radius:8px; }}")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(4)
        v.addWidget(_label("Needs you", f"color:{t.bad}; font-weight:600;"))
        for p in s.problems:
            v.addWidget(_label(p.text, "", wrap=True))
            if p.fix:
                row = QHBoxLayout()
                fix = _label(
                    p.fix, f"color:{t.secondary}; font-family:Menlo,Consolas,monospace; font-size:11px;", wrap=True
                )
                fix.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row.addWidget(fix, 1)
                btn = QPushButton("Open" if p.fix.startswith("http") else "Copy")
                btn.setObjectName("link")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                if p.fix.startswith("http"):
                    btn.clicked.connect(lambda _=False, u=p.fix: self.action_requested.emit(Action("url", u)))
                else:
                    btn.clicked.connect(lambda _=False, f=p.fix: self.copy_requested.emit(f))
                row.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
                v.addLayout(row)
        if not s.forge_up:
            w = QPushButton("Wake EG-FORGE (Wake-on-LAN)")
            w.setObjectName("link")
            w.setCursor(Qt.CursorShape.PointingHandCursor)
            w.clicked.connect(self.wake_requested.emit)
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignLeft)
        return box

    def _section(self, title: str, lines: list, t: themes.Theme) -> QWidget:  # type: ignore[type-arg]
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        v.addWidget(_label(title, "font-weight:600;"))
        for line in lines:
            row = LineRow(line, t, opened=line.text in self.opened)
            row.toggled.connect(self._row_toggled)
            row.action.connect(self.action_requested.emit)
            v.addWidget(row)
        return w

    def _row_toggled(self, key: str, is_open: bool) -> None:
        if is_open:
            self.opened.add(key)
        else:
            self.opened.discard(key)
        self._fit()

    def _events(self, s: Status, t: themes.Theme) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        btn = QPushButton(f"{'▾' if self.events_open else '▸'} Recent events ({len(s.events)})")
        btn.setObjectName("plain")
        btn.setStyleSheet("text-align:left;")
        btn.clicked.connect(self._toggle_events)
        v.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        if self.events_open:
            for e in s.events[:10]:
                when = time.strftime("%d %b %H:%M", time.localtime(e.t))
                colour = t.good if e.kind == "cleared" else t.bad
                text = f"{when}  {'Fixed: ' if e.kind == 'cleared' else ''}{e.text}"
                v.addWidget(_label(text, f"color:{colour}; font-size:11px;", wrap=True))
        return w

    def _toggle_events(self) -> None:
        self.events_open = not self.events_open
        self.rebuild()

    def _quick(self, s: Status, t: themes.Theme) -> QHBoxLayout:
        h = QHBoxLayout()
        oc = QPushButton("OpenCode")
        oc.clicked.connect(lambda: self.action_requested.emit(Action("opencode_app")))
        cl = QPushButton("Claude")
        cl.clicked.connect(lambda: self.action_requested.emit(Action("claude_app")))
        h.addWidget(oc)
        h.addWidget(cl)
        if not s.forge_up:
            wk = QPushButton("Wake EG-FORGE")
            wk.clicked.connect(self.wake_requested.emit)
            h.addWidget(wk)
        h.addStretch(1)
        links = QPushButton("Links")
        menu = QMenu(links)
        for link in s.links:
            act = QAction(link.label, menu)
            act.triggered.connect(lambda _=False, u=link.url: self.action_requested.emit(Action("url", u)))
            menu.addAction(act)
        links.setMenu(menu)
        h.addWidget(links)
        return h

    def _update_row(self, update: Action, t: themes.Theme) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(_label(f"Update available: {update.target}", f"color:{t.best}; font-weight:600;"))
        h.addStretch(1)
        b = QPushButton("Install")
        b.clicked.connect(lambda: self.action_requested.emit(update))
        h.addWidget(b)
        return w

    def _footer(self, t: themes.Theme) -> QHBoxLayout:
        h = QHBoxLayout()
        s = self.status
        text = (
            f"Updated {time.strftime('%H:%M', time.localtime(s.ts))} · read-only"
            if s
            else "Checks every minute · read-only"
        )
        lab = _label(text, f"color:{t.secondary}; font-size:11px;")
        lab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h.addWidget(lab)
        st = QPushButton("Settings")
        st.setObjectName("plain")
        st.clicked.connect(self.settings_requested.emit)
        q = QPushButton("Quit")
        q.setObjectName("plain")
        q.clicked.connect(self.quit_requested.emit)
        h.addWidget(st)
        h.addWidget(q)
        return h

    # ---- placing ----
    def show_at(self, anchor: QRect) -> None:
        """Open under (or above, for a bottom taskbar) the icon, kept inside the screen."""
        self.rebuild()
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.center().x() - WIDTH // 2
        x = max(area.left() + 6, min(x, area.right() - WIDTH - 6))
        if anchor.center().y() < area.center().y():
            y = max(area.top(), anchor.bottom() + 4)
        else:
            y = anchor.top() - self.height() - 4
        y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
        self.move(QPoint(x, y))
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        self.hidden.emit()
        super().hideEvent(event)
