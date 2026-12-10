"""One status line: dot, short text on one row, optional Open button; a click unfolds the details (old LineRow)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QMouseEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from egbar.model import Line
from egbar.ui.theme import Theme


class ElidedLabel(QWidget):
    """Single-line text that ends in … when it does not fit."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(40)

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._text), fm.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self.fontMetrics().height())

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        shown = self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.update()


class LineRow(QWidget):
    action = Signal(object)  # Action
    toggled = Signal(str, bool)  # key, open

    def __init__(self, line: Line, theme: Theme, opened: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.line = line
        self.theme = theme
        self.key = line.text
        self._open = opened and bool(line.detail)
        self._hover = False
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setToolTip(line.detail or line.text)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 1, 4, 1)
        outer.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.setContentsMargins(0, 0, 0, 0)

        self.dot = QLabel()
        self.dot.setFixedSize(6, 6)
        visible = line.level not in ("plain", "quiet")
        colour = theme.level(line.level) if visible else "transparent"
        self.dot.setStyleSheet(f"background:{colour}; border-radius:3px;")
        top.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.label = ElidedLabel(line.text)
        f = QFont(self.label.font())
        if line.level == "best":
            f.setBold(True)
        self.label.setFont(f)
        self.label.setStyleSheet(f"color:{theme.secondary if line.level == 'quiet' else theme.text};")
        top.addWidget(self.label, 1)

        if line.action is not None:
            btn = QPushButton(line.action.label)
            btn.setObjectName("link")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFlat(True)
            btn.clicked.connect(lambda: self.action.emit(line.action))
            top.addWidget(btn, 0)
        self.chevron = QLabel("")
        self.chevron.setStyleSheet(f"color:{theme.tertiary}; font-size:9px;")
        if line.detail:
            top.addWidget(self.chevron, 0)
        outer.addLayout(top)

        self.detail = QLabel(line.detail)
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setStyleSheet(f"color:{theme.secondary}; font-size:11px; padding-left:12px;")
        self.detail.setVisible(self._open)
        outer.addWidget(self.detail)
        self._paint_state()

    def _paint_state(self) -> None:
        self.chevron.setText("▲" if self._open else "▼")
        bg = self.theme.hover if self._hover and self.line.detail else "transparent"
        self.setStyleSheet(f"#row {{ background:{bg}; border-radius:5px; }}")

    def is_open(self) -> bool:
        return self._open

    def set_open(self, value: bool) -> None:
        if not self.line.detail:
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
