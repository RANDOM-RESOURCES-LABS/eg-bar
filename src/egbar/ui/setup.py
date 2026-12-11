"""First-start setup: everything EG Bar found on this computer, a tick box each (ticked), and what it can watch but
did not find (greyed: it asks with the Found card when one appears). Save writes the choices; closing without
saving asks again at the next start. Settings changes any of it later."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from egbar import items
from egbar.model import ItemView
from egbar.ui.settings import item_rows


class SetupDialog(QDialog):
    def __init__(self, views: list[ItemView], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Set up EG Bar")
        self.choices: dict[str, bool] = {}
        self.boxes: dict[str, QCheckBox] = {}

        body = QWidget()
        v = QVBoxLayout(body)
        intro = QLabel(
            "EG Bar found these on this computer. Tick what you want to see in the menu bar panel. "
            "You can change this any time in Settings."
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        rows = item_rows(views)
        found = [r for r in rows if r.found]
        missing = [r for r in rows if not r.found]
        section = ""
        for view in found:
            if view.section != section:
                section = view.section
                head = QLabel(items.SECTIONS.get(section, section))
                head.setStyleSheet("font-weight:600; margin-top:6px;")
                v.addWidget(head)
            cb = QCheckBox(view.name)
            cb.setToolTip(view.about)
            cb.setChecked(True)
            self.boxes[view.key] = cb
            v.addWidget(cb)
            if view.about:
                about = QLabel(view.about)
                about.setWordWrap(True)
                about.setStyleSheet("color:gray; font-size:11px; margin-left:22px;")
                v.addWidget(about)
        if not found:
            v.addWidget(QLabel("Nothing found yet. EG Bar asks when something appears."))
        if missing:
            head = QLabel("Not found yet")
            head.setStyleSheet("font-weight:600; margin-top:10px;")
            v.addWidget(head)
            note = QLabel(
                ", ".join(m.name for m in missing) + ". EG Bar asks whether to show each one when it appears."
            )
            note.setWordWrap(True)
            note.setStyleSheet("color:gray;")
            v.addWidget(note)
        v.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self._save)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)
        outer.addWidget(buttons)
        self.resize(440, 560)

    def _save(self) -> None:
        self.choices = {key: cb.isChecked() for key, cb in self.boxes.items()}
        self.accept()
