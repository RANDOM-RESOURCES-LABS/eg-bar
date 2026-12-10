"""DeepSeek balance (USD) and exact spend today. The key is read from its file into this process and sent only in
the request header; it is never logged, printed or put in a command line."""

from __future__ import annotations

import time

import httpx

from egbar import money, secrets
from egbar.model import SourceResult
from egbar.sources import Context

URL = "https://api.deepseek.com/user/balance"
TIMEOUT = 6.0


def fetch(key: str) -> str:
    with httpx.Client(timeout=TIMEOUT, trust_env=True) as c:
        r = c.get(URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    if r.status_code in (401, 403):
        raise PermissionError
    r.raise_for_status()
    return r.text


def check(ctx: Context) -> SourceResult:
    try:
        key = secrets.deepseek_key()
    except secrets.KeyMissing as e:
        return SourceResult.fail("deepseek", str(e), key_missing=True)
    try:
        body = fetch(key)
    except PermissionError:
        return SourceResult.fail("deepseek", "DeepSeek refused the key (check the key file)")
    except httpx.HTTPError:
        return SourceResult.fail("deepseek", "could not reach DeepSeek")
    finally:
        del key
    try:
        balance = money.parse_balance(body)
    except money.BadAmount as e:
        return SourceResult.fail("deepseek", f"DeepSeek sent an amount we cannot use ({e})")
    with ctx.state.lock:
        day, spent = money.spend_today(ctx.state.get("ds_day"), time.strftime("%Y-%m-%d"), balance)
        ctx.state.set("ds_day", day)
    return SourceResult("deepseek", ok=True, data={"balance": balance, "spent": spent})
