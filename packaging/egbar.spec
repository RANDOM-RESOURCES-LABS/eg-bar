# PyInstaller build for EG Bar. Run from the repo root: uv run pyinstaller packaging/egbar.spec
# macOS -> dist/EG Bar.app (menu bar only, no Dock icon); Windows/Linux -> dist/egbar/ (onedir).
# ruff: noqa
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT / "src"))
from egbar import __version__  # noqa: E402

MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"
# icon files come from the logo drawing: scripts/make_icons.py
ICON = ROOT / "packaging" / ("macos/egbar.icns" if MAC else "windows/egbar.ico")
# Linux: the PNG travels in the build so install.sh can give the desktop entry its icon
DATAS = [] if MAC or WIN else [(str(ROOT / "packaging" / "linux" / "egbar.png"), ".")]

# Qt parts EG Bar never uses: left out to keep the download small.
EXCLUDES = [
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSvgWidgets",
    "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtDBus" if not sys.platform.startswith("linux") else "",
    "tkinter", "unittest", "pydoc",
]
EXCLUDES = [e for e in EXCLUDES if e]

hidden = ["egbar.platform.mac", "egbar.platform.windows", "egbar.platform.linux"]
if MAC:
    hidden += ["AppKit", "Foundation", "UserNotifications", "objc", "keyring.backends.macOS"]
if WIN:
    hidden += ["keyring.backends.Windows"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    hiddenimports=hidden,
    excludes=EXCLUDES,
    datas=DATAS,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EGBar" if MAC else "egbar",
    console=False,
    disable_windowed_traceback=True,  # no error dialog that would wait for a click
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if MAC or WIN else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="egbar")

if MAC:
    app = BUNDLE(
        coll,
        name="EG Bar.app",
        bundle_identifier="com.eg.egbar",
        icon=str(ICON),
        version=__version__,
        info_plist={
            "CFBundleName": "EG Bar",
            "CFBundleDisplayName": "EG Bar",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "14.0",
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "EG Bar checks your home server on your network (read-only).",
        },
    )
