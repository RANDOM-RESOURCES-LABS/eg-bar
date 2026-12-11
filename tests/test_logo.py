"""The logo: drawn at every size, tray colours per state, and icon files the systems can read."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from egbar.ui import logo
from egbar.ui.tray import draw_icon

ROOT = Path(__file__).resolve().parent.parent
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def _qapp() -> QApplication:
    app = QApplication.instance()
    return app if isinstance(app, QApplication) else QApplication([])


def _ico_entries(data: bytes) -> list[tuple[int, bytes]]:
    assert data[:4] == b"\0\0\1\0"
    n = int.from_bytes(data[4:6], "little")
    out = []
    for i in range(n):
        e = data[6 + 16 * i : 22 + 16 * i]
        size, offset = int.from_bytes(e[8:12], "little"), int.from_bytes(e[12:16], "little")
        out.append((e[0] or 256, data[offset : offset + size]))
    return out


def _icns_entries(data: bytes) -> dict[bytes, bytes]:
    assert data[:4] == b"icns" and int.from_bytes(data[4:8], "big") == len(data)
    out, i = {}, 8
    while i < len(data):
        code, length = data[i : i + 4], int.from_bytes(data[i + 4 : i + 8], "big")
        out[code] = data[i + 8 : i + length]
        i += length
    assert i == len(data)
    return out


@pytest.mark.parametrize("size", [16, 32, 256, 1024])
def test_app_icon_is_a_green_box_with_dark_letters(size: int) -> None:
    img = logo.icon(size)
    assert img.width() == img.height() == size
    assert img.pixelColor(0, 0).alpha() == 0  # rounded box inside a margin
    box = img.pixelColor(size // 2, int(size * 0.2))  # above the letters
    assert box.green() > box.red() + 60 and box.green() > box.blue() + 40
    stem = img.pixelColor(int(size * 0.205), size // 2)  # on the E's stem
    assert stem.lightness() < 40


def test_tray_icon_colour_follows_the_state() -> None:
    def box(state: str) -> QColor:
        return QImage(draw_icon(state, 64).toImage()).pixelColor(32, 5)  # box, above the letters

    colours = {s: box(s).name() for s in ("normal", "warn", "bad", "stale")}
    assert len(set(colours.values())) == 4
    assert box("bad").red() > box("bad").green()


def test_ico_and_icns_hold_readable_pngs() -> None:
    entries = _ico_entries(logo.ico_bytes())
    assert [s for s, _ in entries] == list(logo.ICO_SIZES)
    for size, png in entries:
        assert png.startswith(PNG)
        assert QImage.fromData(png).width() == size
    icns = _icns_entries(logo.icns_bytes())
    assert set(icns) == {code for code, _ in logo.ICNS_TYPES}
    for code, size in logo.ICNS_TYPES:
        assert QImage.fromData(icns[code]).width() == size


def test_committed_icon_files_are_valid() -> None:
    """scripts/make_icons.py writes these; builds on every OS use them as they are."""
    assert _ico_entries((ROOT / "packaging/windows/egbar.ico").read_bytes())
    assert b"ic10" in _icns_entries((ROOT / "packaging/macos/egbar.icns").read_bytes())
    assert QImage(str(ROOT / "packaging/linux/egbar.png")).width() == 256
    assert "Icon=egbar" in (ROOT / "packaging/linux/egbar.desktop").read_text()
