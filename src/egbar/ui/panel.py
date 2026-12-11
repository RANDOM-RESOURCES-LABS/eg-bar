"""The panel under the menu bar / tray icon: old EG Bar layout plus Proxies and Harnesses.

Header + Refresh; Needs you (fix with Copy or Open, Wake server when it is off); Heads up (low balances:
slim strips, × to dismiss); sections of LineRows; recent
events (folded); quick actions; footer with Updated time, Settings and Quit. Text only (no rich text from data)."""

from __future__ import annotations

import time
from dataclasses import replace

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QFont, QGuiApplication, QHideEvent, QKeyEvent, QMouseEvent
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

from egbar.model import Action, ItemView, Line, Status
from egbar.ui import theme as themes
from egbar.ui.rows import Coins, ElidedLabel, LineRow

WIDTH = 380
_HEAD = "color:{}; font-size:10px; font-weight:600; letter-spacing:0.6px; padding-left:4px;"
FOUND_SHOWN = 2  # Found card: ask about this many at once; the rest are one line with a way into Settings


def _is_command(fix: str) -> bool:
    """A fix that is a shell command gets a Copy box; plain advice is shown as text."""
    return fix.startswith(("ssh ", "sudo ", "docker ", "opencode ", "egbar ", "Run: "))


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
    dismiss_requested = Signal(str)  # Notice key
    choice_requested = Signal(str, str)  # item key, "show" / "later" / "never" (Found card)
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
        self.detached = False  # dragged off the menu bar: a small window that stays open
        self._shown_key: tuple[object, ...] | None = None  # what the screen shows now
        self._pending = False  # an update waiting for the mouse to leave
        self._waited = 0
        self._flush = QTimer(self)
        self._flush.setInterval(1000)
        self._flush.timeout.connect(self._flush_if_left)
        self._grab: QPoint | None = None  # where in the panel the drag started
        self._start = QPoint()
        self._moved = False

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
    def set_status(self, status: Status | None, stale: bool, busy: bool, error: str = "", force: bool = False) -> None:
        """New data in. Nothing is redrawn when nothing on screen would change, and while the mouse is over the open
        panel a background update waits until it leaves (so the panel never jumps or flickers under the cursor).
        `force`: the owner just asked for this (Refresh, a choice, Dismiss), so it shows at once."""
        key = self._key(status, stale, busy, error)
        if key == self._shown_key and not force:
            return
        self.status, self.stale, self.busy, self.error = status, stale, busy, error
        if not force and self.popup and self.isVisible() and self._mouse_inside():
            self._pending = True
            self._flush.start()
            return
        self._redraw()

    @staticmethod
    def _key(status: Status | None, stale: bool, busy: bool, error: str) -> tuple[object, ...]:
        """What the screen shows: the status without its timestamp, plus the minute in the footer."""
        if status is None:
            return (None, stale, busy, error)
        return (replace(status, ts=0), time.strftime("%H:%M", time.localtime(status.ts)), stale, busy, error)

    def _mouse_inside(self) -> bool:
        return self.frameGeometry().contains(QCursor.pos())

    def _redraw(self) -> None:
        self._pending = False
        self._flush.stop()
        self._shown_key = self._key(self.status, self.stale, self.busy, self.error)
        self.rebuild()

    def _flush_if_left(self) -> None:
        """A waiting update shows once the mouse is gone (checked every second; at most a minute late)."""
        if not self._pending:
            self._flush.stop()
            return
        self._waited += 1
        if not self.isVisible() or not self._mouse_inside() or self._waited >= 60:
            self._waited = 0
            self._redraw()

    def leaveEvent(self, event: QEvent) -> None:
        if self._pending:
            self._redraw()
        super().leaveEvent(event)

    def set_busy(self, busy: bool) -> None:
        if busy != self.busy:
            self.busy = busy
            self._redraw()

    # ---- drawing ----
    def theme(self) -> themes.Theme:
        return themes.current(self.force_dark)

    def rebuild(self) -> None:
        t = self.theme()
        self.setStyleSheet(
            f"#panel {{ background:{t.bg}; border:1px solid {t.divider}; border-radius:12px; }}"
            f"QScrollArea, QScrollArea > QWidget > QWidget {{ background:{t.bg}; }}"
            f"QLabel {{ color:{t.text}; font-size:13px; }}"
            f"QPushButton {{ color:{t.text}; background:{t.button_bg}; border:none; "
            "border-radius:7px; padding:5px 12px; font-size:12px; }"
            f"QPushButton:hover {{ background:{t.hover}; }}"
            f"QPushButton:disabled {{ color:{t.tertiary}; }}"
            f"QPushButton#link {{ color:{t.best}; background:transparent; padding:0 4px; font-size:12px; }}"
            f"QPushButton#link:hover {{ text-decoration:underline; }}"
            f"QPushButton#chev {{ color:{t.tertiary}; background:transparent; padding:0 4px; font-size:17px; }}"
            f"QPushButton#chev:hover {{ color:{t.best}; }}"
            f"QPushButton#plain {{ color:{t.secondary}; background:transparent; padding:3px 6px; }}"
            f"QPushButton#plain:hover {{ color:{t.text}; }}"
            f"QPushButton#accent {{ color:white; background:{t.best}; }}"
            f"QPushButton::menu-indicator {{ width:0; }}"
            f"QMenu {{ background:{t.card}; color:{t.text}; border:1px solid {t.divider}; padding:4px; }}"
            f"QMenu::item {{ padding:5px 14px; border-radius:5px; }}"
            f"QMenu::item:selected {{ background:{t.best}; color:white; }}"
            f"#card {{ background:{t.card}; border-radius:10px; }}"
            f"#needs {{ background:{t.problem_bg}; border-radius:10px; }}"
            f"#notice {{ background:{t.warn_bg}; border-radius:8px; }}"
            f"#found {{ background:{t.card}; border:1px solid {t.divider}; border-radius:10px; }}"
            f"QPushButton#close {{ color:{t.secondary}; background:transparent; padding:0; font-size:15px; "
            "border-radius:11px; }"
            f"QPushButton#close:hover {{ color:{t.text}; background:{t.hover}; }}"
            f"#cmd {{ background:{t.button_bg}; border-radius:6px; }}"
            f"#pill_bad {{ background:{t.problem_bg}; border-radius:11px; }}"
            f"#pill_warn {{ background:{t.warn_bg}; border-radius:11px; }}"
            f"#pill_good {{ background:{t.good_bg}; border-radius:11px; }}"
            f"#pill_idle {{ background:{t.button_bg}; border-radius:10px; }}"
        )
        content = QWidget()
        content.setObjectName("content")
        v = QVBoxLayout(content)
        v.setContentsMargins(12, 12, 12, 14)
        v.setSpacing(6)
        self._header(v, t)
        s = self.status
        if self.error:
            v.addWidget(_label(self.error, f"color:{t.bad}; font-size:12px;", wrap=True))
        if self.stale and s is not None:
            when = time.strftime("%H:%M", time.localtime(s.ts))
            v.addWidget(_label(f"Last good check {when}; showing older data", f"color:{t.warn}; font-size:12px;"))
        if s is None:
            if not self.error:
                v.addWidget(_label("Checking…", f"color:{t.secondary};"))
        else:
            if s.problems:
                v.addSpacing(2)
                v.addWidget(self._needs_you(s, t))
            if s.notices:
                v.addSpacing(2)
                v.addWidget(self._heads_up(s, t))
            asking = [i for i in s.items if i.asking]
            if asking:
                v.addSpacing(2)
                v.addWidget(self._found(asking, t))
            for sec in s.sections:
                v.addSpacing(4)
                v.addWidget(_label(sec.title.upper(), _HEAD.format(t.secondary)))
                v.addWidget(self._card(sec.lines, t))
            if s.events:
                v.addSpacing(2)
                v.addWidget(self._events(s, t))
            if s.update is not None:
                v.addWidget(self._update_row(s.update, t))
            v.addSpacing(4)
            v.addLayout(self._quick(s, t))
        v.addSpacing(2)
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
        want = self.content.sizeHint().height() + 8  # wrapped labels report a little short
        if self.popup:
            screen = self.screen() or QGuiApplication.primaryScreen()
            limit = screen.availableGeometry().height() - 40 if screen else 800
            want = min(want, limit)
        self.setFixedHeight(want)

    def _pill(self, t: themes.Theme) -> QFrame:
        s = self.status
        if self.busy or s is None:
            text, fg, bg = "Checking…", t.secondary, t.button_bg
        elif s.problems:
            n = len(s.problems)
            text, fg, bg = f"{n} need{'s' if n == 1 else ''} you", t.bad, t.problem_bg
        elif self.stale:
            text, fg, bg = "Older data", t.warn, t.warn_bg
        elif s.level == "warn" or s.notices:
            text, fg, bg = "Watch", t.warn, t.warn_bg
        else:
            text, fg, bg = "All good", t.good, t.good_bg
        pill = QFrame()
        kind = {t.problem_bg: "bad", t.warn_bg: "warn", t.good_bg: "good"}.get(bg, "idle")
        pill.setObjectName(f"pill_{kind}")  # styled from the panel sheet: a widget's own sheet drops the rounding
        lay = QHBoxLayout(pill)
        lay.setContentsMargins(10, 0, 10, 0)
        pill.setFixedHeight(22)  # a radius above half the height is ignored, so fix the height
        lay.addWidget(_label(text, f"color:{fg}; background:transparent; font-size:11px; font-weight:600;"))
        return pill

    def _header(self, v: QVBoxLayout, t: themes.Theme) -> None:
        head = QWidget()
        head.setObjectName("head")
        if self.popup:
            head.setToolTip("Drag to keep the panel open as a window" if not self.detached else "Drag to move")
            head.installEventFilter(self)
        h = QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(_label("EG BAR", _HEAD.format(t.secondary).replace("padding-left:4px;", "")))
        title = self.status.title if self.status else "EG"
        col.addWidget(_label(title, "font-size:19px; font-weight:600;"))
        h.addLayout(col)
        h.addStretch(1)
        h.addWidget(self._pill(t), 0, Qt.AlignmentFlag.AlignVCenter)
        b = QPushButton("Refresh")
        b.setEnabled(not self.busy)
        b.clicked.connect(self.refresh_requested.emit)
        h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addWidget(head)

    # ---- dragging off the menu bar ----
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Header drag: the panel follows the mouse; let go after a real move and it stays open as a window."""
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self._start = event.globalPosition().toPoint()
                self._grab = self._start - self.frameGeometry().topLeft()
                self._moved = False
        elif kind == QEvent.Type.MouseMove and isinstance(event, QMouseEvent) and self._grab is not None:
            pos = event.globalPosition().toPoint()
            if self._moved or (pos - self._start).manhattanLength() > 6:
                self._moved = True
                self.move(pos - self._grab)
                return True
        elif kind == QEvent.Type.MouseButtonRelease and self._grab is not None:
            moved, self._grab = self._moved, None
            if moved:
                if not self.detached:
                    self.detach()
                return True
        return super().eventFilter(watched, event)

    def detach(self) -> None:
        """Keep the panel open as a small always-on-top window where it was dropped."""
        if self.detached or not self.popup:
            return
        pos = self.pos()
        self.detached = True
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)  # stays when EG Bar is not in front
        self.move(pos)
        self.rebuild()
        self.show()
        self.raise_()

    def attach(self) -> None:
        """Back to a popup under the menu bar icon (closes when you click elsewhere)."""
        if not self.detached:
            return
        self.detached = False
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)

    def close_if_popup(self) -> None:
        """After a click that opens something: a popup closes, a dragged-off window stays."""
        if not self.detached:
            self.hide()

    def _needs_you(self, s: Status, t: themes.Theme) -> QWidget:
        box = QFrame()
        box.setObjectName("needs")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        v.addWidget(_label("NEEDS YOU", _HEAD.format(t.bad).replace("padding-left:4px;", "")))
        for p in s.problems:
            v.addWidget(_label(p.text, "font-weight:600;", wrap=True))
            if not p.fix:
                continue
            if p.fix.startswith("http"):
                row = QHBoxLayout()
                row.addWidget(_label(p.fix.split("//", 1)[-1], f"color:{t.secondary}; font-size:11px;"), 1)
                btn = QPushButton("Open")
                btn.setObjectName("link")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, u=p.fix: self.action_requested.emit(Action("url", u)))
                row.addWidget(btn)
                v.addLayout(row)
            elif _is_command(p.fix):
                cmd = QFrame()
                cmd.setObjectName("cmd")
                row = QHBoxLayout(cmd)
                row.setContentsMargins(8, 5, 4, 5)
                fix = _label(
                    p.fix, f"color:{t.secondary}; font-family:Menlo,Consolas,monospace; font-size:11px;", wrap=True
                )
                fix.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row.addWidget(fix, 1)
                btn = QPushButton("Copy")
                btn.setObjectName("link")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, f=p.fix: self.copy_requested.emit(f))
                row.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
                v.addWidget(cmd)
            else:
                v.addWidget(_label(p.fix, f"color:{t.secondary}; font-size:12px;", wrap=True))
        if not s.forge_up:
            w = QPushButton("Wake server")
            w.setObjectName("accent")
            w.setCursor(Qt.CursorShape.PointingHandCursor)
            w.clicked.connect(self.wake_requested.emit)
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignLeft)
        return box

    def _heads_up(self, s: Status, t: themes.Theme) -> QWidget:
        """Low balances: worth a look, not broken. One slim strip each (coins, text, Top up, ×); the reason is in
        the tooltip. × hides it until it clears."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        for n in s.notices:
            strip = QFrame()
            strip.setObjectName("notice")
            strip.setFixedHeight(30)
            strip.setToolTip(n.detail or n.text)
            row = QHBoxLayout(strip)
            row.setContentsMargins(10, 0, 4, 0)
            row.setSpacing(8)
            row.addWidget(Coins(t.warn), 0, Qt.AlignmentFlag.AlignVCenter)
            text = ElidedLabel(n.text, t.text)
            f = QFont(text.font())
            f.setPixelSize(12)
            f.setWeight(QFont.Weight.DemiBold)
            text.setFont(f)
            row.addWidget(text, 1)
            if n.action is not None:
                go = QPushButton(n.action.label)
                go.setObjectName("link")
                go.setCursor(Qt.CursorShape.PointingHandCursor)
                go.clicked.connect(lambda _=False, a=n.action: self.action_requested.emit(a))
                row.addWidget(go, 0, Qt.AlignmentFlag.AlignVCenter)
            dismiss = QPushButton("×")
            dismiss.setObjectName("close")
            dismiss.setAccessibleName("Dismiss")
            dismiss.setToolTip("Dismiss: hidden until it clears; it comes back if it happens again.")
            dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
            dismiss.setFixedSize(22, 22)
            dismiss.clicked.connect(lambda _=False, k=n.key: self.dismiss_requested.emit(k))
            row.addWidget(dismiss, 0, Qt.AlignmentFlag.AlignVCenter)
            v.addWidget(strip)
        return w

    def _found(self, asking: list[ItemView], t: themes.Theme) -> QWidget:
        """Something new on this computer: show it, ask again in a week, or never ask (Settings can turn it on)."""
        box = QFrame()
        box.setObjectName("found")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 6)
        v.setSpacing(2)
        v.addWidget(_label("FOUND", _HEAD.format(t.best).replace("padding-left:4px;", "")))
        for it in asking[:FOUND_SHOWN]:
            v.addSpacing(2)
            v.addWidget(_label(f"{it.name} found. Show it?", "font-weight:600;", wrap=True))
            if it.about:
                v.addWidget(_label(it.about, f"color:{t.secondary}; font-size:11px;", wrap=True))
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            for label, choice, name, tip in (
                ("Show", "show", "link", "Show it from now on"),
                ("Not now", "later", "plain", "Hide it and ask again in a week"),
                ("Don't show again", "never", "plain", "Hide it and stop asking; Settings can turn it on later"),
            ):
                b = QPushButton(label)
                b.setObjectName(name)
                b.setToolTip(tip)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, k=it.key, c=choice: self.choice_requested.emit(k, c))
                row.addWidget(b)
            row.addStretch(1)
            v.addLayout(row)
        more = asking[FOUND_SHOWN:]
        if more:
            row = QHBoxLayout()
            row.setContentsMargins(0, 4, 0, 0)
            names = ", ".join(i.name for i in more)
            text = ElidedLabel(f"Also found: {names}", t.secondary)
            text.setToolTip(names)
            row.addWidget(text, 1)
            b = QPushButton("Choose in Settings")
            b.setObjectName("link")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(self.settings_requested.emit)
            row.addWidget(b)
            v.addLayout(row)
        return box

    def _card(self, lines: list[Line], t: themes.Theme) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setContentsMargins(4, 5, 4, 5)
        v.setSpacing(0)
        # sub-lines are folded under the line above them until that line is clicked
        groups: list[tuple[Line, list[Line]]] = []
        for line in lines:
            if line.sub and groups:
                groups[-1][1].append(line)
            else:
                groups.append((line, []))
        for parent, kids in groups:
            opened = parent.text in self.opened
            row = LineRow(parent, t, opened=opened, children=len(kids))
            v.addWidget(row)
            for kid in kids:
                sub = LineRow(kid, t, opened=kid.text in self.opened)
                sub.toggled.connect(self._row_toggled)
                sub.action.connect(self.action_requested.emit)
                sub.setVisible(opened)
                row.toggled.connect(lambda _k, is_open, w=sub: w.setVisible(is_open))
                v.addWidget(sub)
            row.toggled.connect(self._row_toggled)  # after the children are shown/hidden, so the height fits
            row.action.connect(self.action_requested.emit)
        return card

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
        v.setSpacing(3)
        btn = QPushButton(f"{'▾' if self.events_open else '▸'}  Recent events ({len(s.events)})")
        btn.setObjectName("plain")
        btn.setStyleSheet("text-align:left;")
        btn.clicked.connect(self._toggle_events)
        v.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        if self.events_open:
            for e in s.events[:10]:
                when = time.strftime("%d %b %H:%M", time.localtime(e.t))
                colour = t.good if e.kind == "cleared" else t.bad
                text = f"{when}   {'Fixed: ' if e.kind == 'cleared' else ''}{e.text}"
                v.addWidget(_label(text, f"color:{colour}; font-size:11px; padding-left:8px;", wrap=True))
        return w

    def _toggle_events(self) -> None:
        self.events_open = not self.events_open
        self.rebuild()

    def _quick(self, s: Status, t: themes.Theme) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(6)
        oc = QPushButton("OpenCode")
        oc.clicked.connect(lambda: self.action_requested.emit(Action("opencode_app")))
        cl = QPushButton("Claude")
        cl.clicked.connect(lambda: self.action_requested.emit(Action("claude_app")))
        h.addWidget(oc)
        h.addWidget(cl)
        h.addStretch(1)
        links = QPushButton("Links ▾")
        menu = QMenu(links)
        for link in s.links:
            act = QAction(link.label, menu)
            act.triggered.connect(lambda _=False, u=link.url: self.action_requested.emit(Action("url", u)))
            menu.addAction(act)
        links.setMenu(menu)
        h.addWidget(links)
        return h

    def _update_row(self, update: Action, t: themes.Theme) -> QWidget:
        w = QFrame()
        w.setObjectName("card")
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 8, 8, 8)
        h.addWidget(_label(f"Update available: {update.target}", f"color:{t.best}; font-weight:600;"))
        h.addStretch(1)
        b = QPushButton("Install")
        b.setObjectName("accent")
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
        """Open under (or above, for a bottom taskbar) the icon, kept inside the screen. A dragged-off window comes
        back here as the popup."""
        self.attach()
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
