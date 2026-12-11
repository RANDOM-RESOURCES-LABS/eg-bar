"""One status line: status dot, short text, optional open button; a click unfolds the details. Sub-lines (routes,
sessions) sit indented and smaller under their parent; a line with a meter gets a thin bar under its text; a line
running low (a balance or allowance) gets a small stack of coins after its text."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from egbar.model import Line
from egbar.ui.theme import Theme


class ElidedLabel(QWidget):
    """Single-line text that ends in … when it does not fit."""

    def __init__(self, text: str, colour: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self._colour = QColor(colour)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(40)

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._text), fm.height() + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self.fontMetrics().height() + 2)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setPen(self._colour)
        shown = self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.update()


class Meter(QWidget):
    """Thin rounded bar: how full something is (plan use, calls per minute)."""

    def __init__(self, value: int, colour: str, track: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.value = max(0, min(100, value))
        self.colour = QColor(colour)
        self.track = track
        self.setFixedHeight(4)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        track = QColor(self.track) if self.track.startswith("#") else _rgba(self.track)
        p.setBrush(track)
        p.drawRoundedRect(r, 2, 2)
        if self.value:
            p.setBrush(self.colour)
            p.drawRoundedRect(QRectF(r.x(), r.y(), max(4.0, r.width() * self.value / 100), r.height()), 2, 2)


class Coins(QWidget):
    """Four small coins stacked, drawn side on: quiet marker for a balance or allowance running low."""

    W, H = 12, 13

    def __init__(self, colour: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colour = QColor(colour)
        self.setFixedSize(self.W, self.H)
        self.setToolTip("Running low")

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = QColor(self.colour)
        face.setAlphaF(0.55)
        edge = QColor(self.colour)
        edge.setAlphaF(0.95)
        p.setPen(edge)
        p.setBrush(face)
        for i, dx in enumerate((0.0, 1.0, -0.5, 0.5)):  # bottom coin first; a little uneven, like a real stack
            y = self.H - 4.0 - i * 3.0
            p.drawRoundedRect(QRectF(1.0 + dx, y, 9.0, 3.2), 1.5, 1.5)


def _rgba(css: str) -> QColor:
    """'rgba(r,g,b,a)' with a in 0..1 -> QColor."""
    inner = css[css.index("(") + 1 : css.rindex(")")]
    r, g, b, a = (x.strip() for x in inner.split(","))
    c = QColor(int(r), int(g), int(b))
    c.setAlphaF(float(a))
    return c


class LineRow(QWidget):
    action = Signal(object)  # Action
    toggled = Signal(str, bool)  # key, open

    def __init__(
        self, line: Line, theme: Theme, opened: bool = False, children: int = 0, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.line = line
        self.theme = theme
        self.key = line.text
        self.kid_count = children  # sub-lines folded under this row (sessions, routes)
        self.foldable = bool(line.detail) or children > 0
        self._open = opened and self.foldable
        self._hover = False
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setToolTip(line.detail or line.text)
        if self.foldable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22 if line.sub else 6, 3 if not line.sub else 1, 6, 3 if not line.sub else 1)
        outer.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.setContentsMargins(0, 0, 0, 0)

        visible = line.level not in ("plain", "quiet")
        size = 6 if line.sub else 8
        self.dot = QLabel()
        self.dot.setFixedSize(size, size)
        colour = theme.level(line.level) if visible else (theme.tertiary if not line.sub else "transparent")
        if line.level == "quiet" and not line.sub:
            colour = theme.tertiary
        self.dot.setStyleSheet(f"background:{colour}; border-radius:{size // 2}px;")
        top.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)

        dim = line.level == "quiet" or (line.sub and line.level == "plain")
        text_colour = theme.secondary if dim else theme.text
        self.label = ElidedLabel(line.text, text_colour)
        f = QFont(self.label.font())
        f.setPixelSize(12 if line.sub else 13)
        if line.level == "best":
            f.setWeight(QFont.Weight.DemiBold)
        self.label.setFont(f)
        top.addWidget(self.label, 1)
        if line.low:
            top.addWidget(Coins(theme.warn), 0, Qt.AlignmentFlag.AlignVCenter)

        if children:
            count = QLabel(str(children))
            count.setStyleSheet(
                f"color:{theme.secondary}; background:{theme.button_bg}; border-radius:8px; "
                "padding:0 6px; font-size:11px;"
            )
            count.setToolTip(f"{children} more: click to show")
            count.setFixedHeight(16)
            count.setAlignment(Qt.AlignmentFlag.AlignCenter)
            top.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)
        if line.action is not None:
            plain_open = line.action.label == "Open"
            btn = QPushButton("›" if plain_open else line.action.label)
            btn.setObjectName("chev" if plain_open else "link")
            btn.setToolTip(line.action.label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFlat(True)
            btn.clicked.connect(lambda: self.action.emit(line.action))
            top.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.chevron = QLabel("")
        self.chevron.setFixedWidth(10)
        self.chevron.setStyleSheet(f"color:{theme.tertiary}; font-size:10px;")
        if self.foldable:
            top.addWidget(self.chevron, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(top)

        if line.meter is not None:
            meter_colour = theme.level(line.level) if visible else theme.best
            m = Meter(line.meter, meter_colour, theme.track)
            m.setContentsMargins(0, 0, 0, 0)
            wrap = QHBoxLayout()
            wrap.setContentsMargins(size + 8, 1, 18, 1)
            wrap.addWidget(m)
            outer.addLayout(wrap)

        self.detail = QLabel(line.detail)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setStyleSheet(
            f"color:{theme.secondary}; font-size:11px; padding-left:{size + 8}px; padding-bottom:2px;"
        )
        self.detail.setVisible(self._open)
        outer.addWidget(self.detail)
        self._paint_state()

    def _paint_state(self) -> None:
        show = self._hover or self._open or self.kid_count > 0  # a folded group always shows its arrow
        self.chevron.setText(("▴" if self._open else "▾") if show else "")
        bg = self.theme.hover if self._hover and self.foldable else "transparent"
        self.setStyleSheet(f"#row {{ background:{bg}; border-radius:6px; }}")

    def is_open(self) -> bool:
        return self._open

    def set_open(self, value: bool) -> None:
        if not self.foldable:
            return
        self._open = value
        self.detail.setVisible(value)
        self._paint_state()
        self.toggled.emit(self.key, value)

    def enterEvent(self, event: object) -> None:  # type: ignore[override]
        self._hover = True
        self._paint_state()

    def leaveEvent(self, event: object) -> None:  # type: ignore[override]
        self._hover = False
        self._paint_state()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_open(not self._open)
