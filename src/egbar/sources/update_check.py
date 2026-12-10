"""Is there a newer EG Bar release on GitHub? The repo is private, so the token comes from Keychain / Credential
Manager (`github-pat`) or `gh auth token`; it goes only into the request header."""

from __future__ import annotations

import re

import httpx

from egbar import __version__, secrets
from egbar.config import REPO
from egbar.model import SourceResult
from egbar.sources import Context

API = f"https://api.github.com/repos/{REPO}/releases/latest"
VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def parse_version(tag: str) -> tuple[int, int, int] | None:
    m = VERSION.match(tag.strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def newer(tag: str, current: str = __version__) -> bool:
    a, b = parse_version(tag), parse_version(current)
    return a is not None and b is not None and a > b


def headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def check(ctx: Context) -> SourceResult:
    try:
        token = secrets.github_token()
    except secrets.KeyMissing as e:
        return SourceResult.fail("update_check", f"cannot check for updates: {e}")
    try:
        with httpx.Client(timeout=10, trust_env=True) as c:
            r = c.get(API, headers=headers(token))
    except httpx.HTTPError:
        return SourceResult.fail("update_check", "cannot check for updates: GitHub not reachable")
    finally:
        del token
    if r.status_code == 404:
        return SourceResult("update_check", ok=True, data={"latest": None, "newer": False, "current": __version__})
    if r.status_code != 200:
        return SourceResult.fail("update_check", f"cannot check for updates: GitHub answered {r.status_code}")
    try:
        rel = r.json()
        tag = str(rel["tag_name"])
        assets = {str(a["name"]): int(a["id"]) for a in rel.get("assets", [])}
    except (ValueError, KeyError, TypeError):
        return SourceResult.fail("update_check", "cannot check for updates: unexpected answer from GitHub")
    return SourceResult(
        "update_check",
        ok=True,
        data={
            "latest": tag,
            "newer": newer(tag),
            "current": __version__,
            "assets": assets,
            "url": rel.get("html_url", ""),
        },
    )
