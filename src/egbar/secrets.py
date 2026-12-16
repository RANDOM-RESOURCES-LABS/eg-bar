"""Read keys from where they live. Values stay in this process: never logged, printed or put in a command line."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from egbar import procs
from egbar.config import home


class KeyMissing(Exception):
    """No key where it should be. The message says where to put it (never the value)."""


def keys_dir() -> Path:
    """EG Bar's own key folder (one file per provider, e.g. deepseek.key), the same under every OS's home."""
    return home() / ".config" / "egbar" / "keys"


def deepseek_key_path() -> Path:
    """Where the DeepSeek key was kept before EG Bar had its own key folder (still read)."""
    return home() / ".config" / "opencode" / "deepseek.key"


ENV_KEYS = {  # balance kind -> the environment variable its provider's own tools use for the key
    "deepseek": "DEEPSEEK_API_KEY",
    "moonshot": "MOONSHOT_API_KEY",  # one variable for both Moonshot platforms: read as the global one only, so one
    # key is never sent to both (a China key is refused there and the line says to add Moonshot China in Settings)
}


def balance_key(kind: str, key_file: str = "") -> str:
    """The key for a balance. A key file named in Settings is the only place looked at; otherwise EG Bar's key
    folder, the older DeepSeek place, the provider's environment variable, then Keychain / Credential Manager item
    `<kind>-api-key`. KeyMissing says where to put it."""
    if key_file:
        return read_key_file(Path(key_file).expanduser())
    places = [keys_dir() / f"{kind}.key"]
    if kind == "deepseek":
        places.append(deepseek_key_path())
    for p in places:
        if p.is_file():
            return read_key_file(p)
    env = ENV_KEYS.get(kind)
    if env and (v := os.environ.get(env, "").strip()) and len(v) >= 8 and not any(c.isspace() for c in v):
        return v
    if v := from_keyring(f"{kind}-api-key"):
        return v
    raise KeyMissing(f"key missing: put it in {places[0]} (clipboard method)")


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


def from_keyring(service: str) -> str | None:
    """A secret from Keychain / Credential Manager, or None (no item, no backend on headless Linux, locked)."""
    try:
        import keyring

        v = keyring.get_password(service, _user())
    except Exception:
        return None
    return v.strip() if v and v.strip() else None


def github_token() -> str:
    """GitHub token for the private repo: Keychain / Credential Manager item `github-pat`, else `gh auth token`."""
    if token := from_keyring("github-pat"):
        return token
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
