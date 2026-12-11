"""In-app update from a GitHub release: download this OS's asset and SHA256SUMS, verify, swap, restart.

Only the installed (frozen) app updates itself; a source run (`uv run egbar`) is told to pull the repo instead.
The GitHub token goes only into request headers (secrets.github_token)."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import httpx

from egbar import secrets
from egbar.config import REPO
from egbar.platform import frozen
from egbar.sources.update_check import headers

ASSETS = {
    "darwin": "EG-Bar-macos-x86_64.zip",
    "win32": "EG-Bar-windows-x64-setup.exe",
    "linux": "EG-Bar-linux-x86_64.tar.gz",
}


class UpdateFailed(Exception):
    """Plain sentence for the screen."""


def asset_name() -> str:
    return ASSETS.get(sys.platform, ASSETS["linux"])


def parse_sums(text: str) -> dict[str, str]:
    """`sha256sum` format: '<64 hex>  <name>' per line."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and len(parts[0]) == 64 and all(c in "0123456789abcdef" for c in parts[0].lower()):
            out[parts[1].lstrip("*")] = parts[0].lower()
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(client: httpx.Client, asset_id: int, dest: Path) -> None:
    url = f"https://api.github.com/repos/{REPO}/releases/assets/{asset_id}"
    # httpx drops the Authorization header when GitHub redirects to its storage host.
    with client.stream("GET", url, headers={"Accept": "application/octet-stream"}, follow_redirects=True) as r:
        if r.status_code != 200:
            raise UpdateFailed(f"download failed (GitHub answered {r.status_code})")
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)


def download_verified(assets: dict[str, int], workdir: Path) -> Path:
    name = asset_name()
    if name not in assets or "SHA256SUMS" not in assets:
        raise UpdateFailed(f"the release has no {name} or SHA256SUMS")
    try:
        token = secrets.github_token()
    except secrets.KeyMissing as e:
        raise UpdateFailed(str(e)) from e
    try:
        with httpx.Client(timeout=60, headers=headers(token), trust_env=True) as c:
            del token
            sums_path = workdir / "SHA256SUMS"
            _download(c, assets["SHA256SUMS"], sums_path)
            target = workdir / name
            _download(c, assets[name], target)
    except httpx.HTTPError as e:
        raise UpdateFailed("download failed (network)") from e
    want = parse_sums(sums_path.read_text(encoding="utf-8", errors="replace")).get(name)
    if not want:
        raise UpdateFailed(f"SHA256SUMS does not list {name}")
    if sha256(target) != want:
        raise UpdateFailed("the download does not match its checksum; nothing was changed")
    return target


def _mac_app_path() -> Path:
    # sys.executable = .../EG Bar.app/Contents/MacOS/EGBar
    return Path(sys.executable).resolve().parents[2]


def install(assets: dict[str, int]) -> str:
    """Download, verify and install. Returns what happens next (the app restarts itself)."""
    if not frozen():
        raise UpdateFailed("this is a source run: update it with git pull, then uv sync")
    work = Path(tempfile.mkdtemp(prefix="egbar-update-"))
    target = download_verified(assets, work)
    if sys.platform == "darwin":
        app = _mac_app_path()
        unpacked = work / "unpacked"
        unpacked.mkdir()
        r = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(target), str(unpacked)], capture_output=True, timeout=120)
        new = unpacked / app.name
        if r.returncode != 0 or not new.is_dir():
            raise UpdateFailed("the download could not be unpacked; nothing was changed")
        previous = app.with_name(app.name + ".previous")
        shutil.rmtree(previous, ignore_errors=True)
        app.rename(previous)
        try:
            shutil.move(str(new), str(app))
        except OSError as e:
            previous.rename(app)
            raise UpdateFailed("the new app could not be put in place; the old one is back") from e
        return "restart"
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([str(target), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], creationflags=flags)
        return "quit"  # the installer closes EG Bar's files and starts the new one
    root = Path(sys.executable).resolve().parent
    staging = root.with_name(root.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    with tarfile.open(target) as t:
        t.extractall(staging, filter="data")
    inner = staging / "egbar"
    if not (inner / "egbar").is_file():
        raise UpdateFailed("the download did not hold the app; nothing was changed")
    previous = root.with_name(root.name + ".previous")
    shutil.rmtree(previous, ignore_errors=True)
    root.rename(previous)
    inner.rename(root)
    shutil.rmtree(staging, ignore_errors=True)
    return "restart"


def installed_root() -> Path | None:
    """The installed app folder (EG Bar.app on the Mac, the egbar folder on Linux); None for a source run or
    Windows (its installer replaces files in place)."""
    if not frozen() or sys.platform == "win32":
        return None
    return _mac_app_path() if sys.platform == "darwin" else Path(sys.executable).resolve().parent


def remove_previous() -> bool:
    """After an update the old copy waits beside the new one only until the new one runs: then it goes, so one EG Bar
    stays on the computer. Called at start. True when a copy was removed."""
    root = installed_root()
    if root is None:
        return False
    previous = root.with_name(root.name + ".previous")
    if not previous.exists():
        return False
    shutil.rmtree(previous, ignore_errors=True)
    return not previous.exists()


def restart_command() -> list[str] | None:
    """How to start the new copy. Under the LaunchAgent a non-zero exit is enough (launchd restarts it)."""
    if sys.platform == "darwin":
        if os.environ.get("XPC_SERVICE_NAME") == "com.eg.egbar":
            return None
        return ["/usr/bin/open", "-n", str(_mac_app_path())]
    return [sys.executable]
