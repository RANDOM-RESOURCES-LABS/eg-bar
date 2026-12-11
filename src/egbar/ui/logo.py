"""The EG Bar logo, drawn in code (no image files, no fonts: the same shapes on every OS).

The mark is "EG/" in square-cut, terminal-style letters, dark on a green box.
- app icon: the box with a margin (Dock, Finder, installer, windows);
- tray icon (Windows / Linux) and the macOS menu bar: the box filling the square; on Windows / Linux the box takes
  the state colour (amber, red, grey when stale), on the Mac the bar shows its own symbol for those.

Shapes are on a 1024 grid and scaled, so every size comes from the same drawing."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QImageWriter, QLinearGradient, QPainter, QPainterPath, QPolygonF

GRID = 1024.0
BODY = QRectF(100, 100, 824, 824)  # the box inside the canvas (Apple's icon grid)
BODY_RADIUS = 150.0
FULL = QRectF(24, 24, 976, 976)  # tray and menu bar: the box fills the square
FULL_RADIUS = 200.0

BOXES = {  # top -> bottom
    "normal": ("#5dff9e", "#10b35a"),
    "warn": ("#ffc247", "#d27a00"),
    "bad": ("#ff6a5e", "#c42218"),
    "stale": ("#b4b4b9", "#6e6e73"),
}
INK = "#04140b"  # the letters: near-black with a green cast


def _rect(x: float, y: float, w: float, h: float) -> QPainterPath:
    p = QPainterPath()
    p.addRect(QRectF(x, y, w, h))
    return p


def _clip_corners(shape: QPainterPath, box: QRectF, cut: float) -> QPainterPath:
    """Square letters with their outer corners cut at 45 degrees (the terminal look)."""
    x0, y0, x1, y1 = box.left(), box.top(), box.right(), box.bottom()
    octagon = QPainterPath()
    octagon.addPolygon(
        QPolygonF(
            [
                QPointF(x0 + cut, y0),
                QPointF(x1 - cut, y0),
                QPointF(x1, y0 + cut),
                QPointF(x1, y1 - cut),
                QPointF(x1 - cut, y1),
                QPointF(x0 + cut, y1),
                QPointF(x0, y1 - cut),
                QPointF(x0, y0 + cut),
            ]
        )
    )
    octagon.closeSubpath()
    return shape.intersected(octagon)


def _union(parts: list[QPainterPath]) -> QPainterPath:
    out = QPainterPath()
    for part in parts:
        out = out.united(part)
    return out


def letter_e(x: float, y: float, w: float, h: float, t: float) -> QPainterPath:
    mid = y + (h - t) / 2
    shape = _union([_rect(x, y, t, h), _rect(x, y, w, t), _rect(x, mid, w * 0.78, t), _rect(x, y + h - t, w, t)])
    return _clip_corners(shape, QRectF(x, y, w, h), t * 0.55)


def letter_g(x: float, y: float, w: float, h: float, t: float) -> QPainterPath:
    mid = y + (h - t) / 2
    shape = _union(
        [
            _rect(x, y, w, t),  # top
            _rect(x, y, t, h),  # left
            _rect(x, y + h - t, w, t),  # bottom
            _rect(x + w - t, mid, t, h - (mid - y)),  # right, lower half
            _rect(x + w * 0.48, mid, w * 0.52, t),  # the bar going in
        ]
    )
    return _clip_corners(shape, QRectF(x, y, w, h), t * 0.55)


def slash(x: float, y: float, w: float, h: float, t: float) -> QPainterPath:
    foot = t * 1.12  # horizontal width of the stroke, so it looks as heavy as the letters
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(x, y + h), QPointF(x + foot, y + h), QPointF(x + w, y), QPointF(x + w - foot, y)]))
    p.closeSubpath()
    return p


def mark_path() -> QPainterPath:
    """'EG/' on the 1024 grid, centred."""
    h, t, gap = 300.0, 76.0, 44.0
    we, wg, ws = 190.0, 214.0, 150.0
    x = (GRID - (we + wg + ws + 2 * gap)) / 2
    y = (GRID - h) / 2
    return _union(
        [
            letter_e(x, y, we, h, t),
            letter_g(x + we + gap, y, wg, h, t),
            slash(x + we + wg + 2 * gap, y, ws, h, t),
        ]
    )


def _canvas(size: int) -> tuple[QImage, QPainter]:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / GRID, size / GRID)
    p.setPen(Qt.PenStyle.NoPen)
    return img, p


def icon(size: int, state: str = "normal", tray: bool = False) -> QImage:
    """App icon, or with `tray` the box filling the square with the mark larger, so it reads at 16 px."""
    top, bottom = BOXES.get(state, BOXES["normal"])
    body, radius = (FULL, FULL_RADIUS) if tray else (BODY, BODY_RADIUS)
    img, p = _canvas(size)
    g = QLinearGradient(QPointF(0, body.top()), QPointF(0, body.bottom()))
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    p.setBrush(g)
    p.drawRoundedRect(body, radius, radius)
    if size >= 128:  # faint scan lines: the screen look, only where they can be seen
        box = QPainterPath()
        box.addRoundedRect(body, radius, radius)
        p.save()
        p.setClipPath(box)
        p.setBrush(QColor(0, 0, 0, 14))
        y = body.top()
        while y < body.bottom():
            p.drawRect(QRectF(body.left(), y, body.width(), 8))
            y += 24
        p.restore()
    if tray:
        p.translate(GRID / 2, GRID / 2)
        p.scale(1.3, 1.3)
        p.translate(-GRID / 2, -GRID / 2)
    p.setBrush(QColor(INK))
    p.drawPath(mark_path())
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    QImageWriter(buf, QByteArray(b"PNG")).write(img)
    buf.close()
    return bytes(data.data())


# ---------- icon files (written by scripts/make_icons.py, kept in packaging/) ----------
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
ICNS_TYPES = (  # type code, pixel size
    (b"icp4", 16),
    (b"icp5", 32),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic13", 256),
    (b"ic09", 512),
    (b"ic14", 512),
    (b"ic10", 1024),
)


def ico_bytes(sizes: tuple[int, ...] = ICO_SIZES) -> bytes:
    """Windows .ico with PNG entries (Vista and later read these)."""
    pngs = [png_bytes(icon(s)) for s in sizes]
    head = b"\0\0\1\0" + len(sizes).to_bytes(2, "little")
    offset = 6 + 16 * len(sizes)
    entries = b""
    for s, data in zip(sizes, pngs, strict=True):
        dim = 0 if s >= 256 else s  # 0 means 256
        entries += bytes([dim, dim, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little")
        entries += len(data).to_bytes(4, "little") + offset.to_bytes(4, "little")
        offset += len(data)
    return head + entries + b"".join(pngs)


def icns_bytes() -> bytes:
    """macOS .icns with PNG entries (10.7 and later)."""
    cache: dict[int, bytes] = {}
    body = b""
    for code, s in ICNS_TYPES:
        data = cache.setdefault(s, png_bytes(icon(s)))
        body += code + (8 + len(data)).to_bytes(4, "big") + data
    return b"icns" + (8 + len(body)).to_bytes(4, "big") + body
