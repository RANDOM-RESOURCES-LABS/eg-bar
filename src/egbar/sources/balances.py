"""Paid balances read from the providers (DeepSeek, Moonshot, OpenRouter), with an exact spend today.

Which ones: every balance named in Settings, plus any provider whose key is already where keys usually are (EG Bar's
key folder, the provider's environment variable, Keychain / Credential Manager). Keys are read into this process and
sent only in the request header: never logged, printed or put in a command line. Each balance is checked on its own
thread with its own timeout, so one slow provider never hides the others."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from egbar import money, secrets
from egbar.config import BALANCE_KINDS, Balance
from egbar.model import SourceResult
from egbar.sources import Context

TIMEOUT = 6.0


@dataclass(frozen=True)
class Kind:
    url: str
    parse: Callable[[str], tuple[Decimal, str]]
    top_up: str
    refused: str = "refused the key (check the key file)"


KINDS: dict[str, Kind] = {
    "deepseek": Kind(
        "https://api.deepseek.com/user/balance", money.parse_deepseek, "https://platform.deepseek.com/top_up"
    ),
    "moonshot": Kind(
        "https://api.moonshot.ai/v1/users/me/balance",
        lambda b: money.parse_moonshot(b, "USD"),
        "https://platform.moonshot.ai",
        "refused the key (a key from platform.moonshot.cn: add Moonshot China in Settings with its key file)",
    ),
    "moonshot_cn": Kind(
        "https://api.moonshot.cn/v1/users/me/balance",
        lambda b: money.parse_moonshot(b, "CNY"),
        "https://platform.moonshot.cn",
    ),
    "openrouter": Kind(
        "https://openrouter.ai/api/v1/credits",
        money.parse_openrouter,
        "https://openrouter.ai/settings/credits",
        "refused the key (reading credits needs an OpenRouter management key)",
    ),
}


def top_up_url(kind: str) -> str:
    k = KINDS.get(kind)
    return k.top_up if k else ""


def fetch(url: str, key: str) -> str:
    with httpx.Client(timeout=TIMEOUT, trust_env=True) as c:
        r = c.get(url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    if r.status_code in (401, 403):
        raise PermissionError
    r.raise_for_status()
    return r.text


def wanted(ctx: Context) -> list[tuple[Balance, bool]]:
    """(balance, named in Settings). Unnamed kinds count only when their key is already somewhere usual."""
    named = {b.kind: b for b in ctx.config.balances}
    out = [(b, True) for b in ctx.config.balances]
    for kind in BALANCE_KINDS:
        if kind in named:
            continue
        try:
            secrets.balance_key(kind)
        except secrets.KeyMissing:
            continue
        out.append((Balance(kind), False))
    return out


def check_one(ctx: Context, b: Balance) -> dict[str, Any]:
    name = b.name or BALANCE_KINDS[b.kind]
    res: dict[str, Any] = {"kind": b.kind, "name": name, "low": b.low_dec(), "top_up": top_up_url(b.kind)}
    kind = KINDS[b.kind]
    try:
        key = secrets.balance_key(b.kind, b.key_file)
    except secrets.KeyMissing as e:
        return {**res, "ok": False, "error": str(e), "key_missing": True}
    try:
        body = fetch(kind.url, key)
    except PermissionError:
        return {**res, "ok": False, "error": f"{name} {kind.refused}"}
    except httpx.HTTPError:
        return {**res, "ok": False, "error": f"could not reach {name}"}
    finally:
        del key
    try:
        balance, currency = kind.parse(body)
    except money.BadAmount as e:
        return {**res, "ok": False, "error": f"{name} sent an amount we cannot use ({e})"}
    state_key = "ds_day" if b.kind == "deepseek" else f"bal_day_{b.kind}"
    with ctx.state.lock:
        day, spent = money.spend_today(ctx.state.get(state_key), time.strftime("%Y-%m-%d"), balance, currency)
        ctx.state.set(state_key, day)
    return {**res, "ok": True, "error": "", "balance": balance, "currency": currency, "spent": spent}


def check(ctx: Context) -> SourceResult:
    todo = wanted(ctx)
    if not todo:
        return SourceResult("balances", ok=True, data={"balances": []})
    with ThreadPoolExecutor(max_workers=len(todo)) as pool:
        results = list(pool.map(lambda pair: {**check_one(ctx, pair[0]), "named": pair[1]}, todo))
    return SourceResult("balances", ok=True, data={"balances": results})
