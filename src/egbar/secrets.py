"""Read keys from where they live. Values stay in this process: never logged, printed or put in a command line."""

from __future__ import annotations

import sys
from pathlib import Path

from egbar import procs
from egbar.config import home


class KeyMissing(Exception):
    """No key where it should be. The message says where to put it (never the value)."""


def deepseek_key_path() -> Path:
    return home() / ".config" / "opencode" / "deepseek.key"


def read_key_file(path: Path) -> str:
    try:
        key = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError as e:
        raise KeyMissing(f"key missing: put it in {path} (clipboard method)") from e
    except OSError as e:
        raise KeyMissing(f"key file {path} could not be read") from e
    if not key or len(key) < 8 or any(c.isspace() for c in key):
        raise KeyMissing(f"key file {path} does not hold a key")
    return key


def deepseek_key() -> str:
    return read_key_file(deepseek_key_path())


def github_token() -> str:
    """GitHub token for the private repo: Keychain / Credential Manager item `github-pat`, else `gh auth token`."""
    try:
        import keyring

        user = _user()
        token = keyring.get_password("github-pat", user)
        if token and token.strip():
            return token.strip()
    except Exception:  # no backend (headless Linux) or locked keychain: fall through to gh
        pass
    try:
        r = procs.run(["gh", "auth", "token"], timeout=10)
    except (procs.ToolMissing, procs.ToolTimeout) as e:
        raise KeyMissing("no GitHub token: add Keychain item github-pat or sign in with gh") from e
    token = r.out.strip()
    if r.code != 0 or not token:
        raise KeyMissing("no GitHub token: add Keychain item github-pat or sign in with gh")
    return token


def _user() -> str:
    import getpass

    try:
        return getpass.getuser()
    except Exception:
        return "user" if sys.platform == "win32" else ""
