"""A small table of rows the owner adds and removes in Settings (harnesses, providers, balances, servers, model names).
Each column is a text field, a number or a choice list; every row ends with a Remove button."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

Cell = QLineEdit | QSpinBox | QComboBox


@dataclass(frozen=True)
class Column:
    label: str
    placeholder: str = ""
    choices: dict[str, str] = field(default_factory=dict)  # value -> shown text: a choice list
    number: bool = False  # 0 .. 10,000,000; 0 reads as "none"
    tip: str = ""


class RowGrid(QWidget):
    def __init__(
        self, columns: list[Column], add_label: str, choice_counts: bool = False, parent: QWidget | None = None
    ) -> None:
        """choice_counts: a row whose only entry is its choice (a balance: just the provider) is kept."""
        super().__init__(parent)
        self.columns = columns
        self.choice_counts = choice_counts
        self.rows: list[tuple[Cell, ...]] = []  # each row: its cells, then its Remove button last
        self._next = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.grid = QGridLayout()
        for i, col in enumerate(columns):
            head = QLabel(col.label)
            head.setToolTip(col.tip)
            self.grid.addWidget(head, 0, i)
        outer.addLayout(self.grid)
        add = QPushButton(add_label)
        add.clicked.connect(lambda: self.add_row([]))
        outer.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)

    def add_row(self, values: list[str | int]) -> tuple[Cell, ...]:
        self._next += 1  # grid rows are never reused, so a removed row leaves no clash
        cells: list[Cell] = []
        for i, col in enumerate(self.columns):
            v = values[i] if i < len(values) else None
            cell: Cell
            if col.choices:
                cell = QComboBox()
                for value, text in col.choices.items():
                    cell.addItem(text, value)
                idx = cell.findData(v) if v is not None else 0
                cell.setCurrentIndex(max(0, idx))
            elif col.number:
                cell = QSpinBox()
                cell.setRange(0, 10_000_000)
                cell.setSpecialValueText("none")
                cell.setValue(int(v) if isinstance(v, int) else 0)
            else:
                cell = QLineEdit(str(v) if v is not None else "")
                cell.setPlaceholderText(col.placeholder)
            cell.setToolTip(col.tip)
            self.grid.addWidget(cell, self._next, i)
            cells.append(cell)
        remove = QPushButton("Remove")
        self.grid.addWidget(remove, self._next, len(self.columns))
        row = (*cells, remove)
        remove.clicked.connect(lambda: self.remove_row(row[0]))
        self.rows.append(row)  # type: ignore[arg-type]
        return row  # type: ignore[return-value]

    def remove_row(self, first: QWidget) -> None:
        for row in self.rows:
            if row[0] is first:
                for w in row:
                    w.hide()
                    w.deleteLater()
                self.rows.remove(row)
                return

    def values(self) -> list[list[str | int]]:
        """Every row's values (text stripped, choice values, numbers), leaving out rows with nothing typed."""
        out: list[list[str | int]] = []
        for row in self.rows:
            vals: list[str | int] = []
            typed = False
            for cell in row[: len(self.columns)]:
                if isinstance(cell, QComboBox):
                    vals.append(str(cell.currentData()))
                    typed = typed or self.choice_counts
                elif isinstance(cell, QSpinBox):
                    vals.append(cell.value())
                    typed = typed or cell.value() > 0
                else:
                    vals.append(cell.text().strip())
                    typed = typed or bool(cell.text().strip())
            if typed:
                out.append(vals)
        return out
