"""Write the EG Bar icon files from the logo drawing (src/egbar/ui/logo.py) into packaging/.

Run after changing the logo: QT_QPA_PLATFORM=offscreen uv run python scripts/make_icons.py
The files are committed, so builds on every OS use the same icons without extra tools."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from egbar.ui import logo  # noqa: E402

TARGETS = {
    ROOT / "packaging" / "macos" / "egbar.icns": logo.icns_bytes,
    ROOT / "packaging" / "windows" / "egbar.ico": logo.ico_bytes,
    ROOT / "packaging" / "linux" / "egbar.png": lambda: logo.png_bytes(logo.icon(256)),
}


def main() -> int:
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    for path, make in TARGETS.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        data = make()
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        print(f"{path.relative_to(ROOT)}  {len(data):,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
