"""Balance maths (MONEY_RULES, display only but exact): Decimal end to end, no float anywhere, the currency kept
with every amount.

Spend today = balance at the first check after midnight minus balance now; a top-up (balance went up) restarts the
count from the new balance. Display rounding: 2 places, ROUND_HALF_UP, once, at formatting time."""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

MAX_BALANCE = Decimal("1000000")  # anything above this is not a real prepaid balance: treat as malformed
CENT = Decimal("0.01")


class BadAmount(ValueError):
    """The provider sent an amount we will not show (malformed, negative, absurd, wrong currency)."""


def to_decimal(v: Any, allow_negative: bool = False) -> Decimal:
    if isinstance(v, bool | float):
        raise BadAmount("amounts must arrive as text or Decimal, never float")
    if isinstance(v, int | str | Decimal):
        try:
            d = Decimal(str(v).strip()) if not isinstance(v, Decimal) else v
        except InvalidOperation as e:
            raise BadAmount("not a number") from e
    else:
        raise BadAmount("not a number")
    if not d.is_finite():
        raise BadAmount("not a finite number")
    if d.is_zero():
        d = d.copy_abs()  # DeepSeek sends "-0.00" for an empty balance: show $0.00, not $-0.00
    if d < 0 and not allow_negative:
        raise BadAmount("negative balance")
    if abs(d) > MAX_BALANCE:
        raise BadAmount("balance too large to be real")
    if d.as_tuple().exponent < -8:  # type: ignore[operator]
        raise BadAmount("too many decimal places")
    return d


def _json(body: str) -> dict[str, Any]:
    try:
        d = json.loads(body, parse_float=Decimal)
    except ValueError as e:
        raise BadAmount("unreadable answer") from e
    if not isinstance(d, dict):
        raise BadAmount("unreadable answer")
    return d


CURRENCIES = {"USD", "CNY"}


def parse_balance(body: str, currency: str = "USD") -> Decimal:
    """`currency` total_balance from DeepSeek's /user/balance answer. Floats in the JSON are parsed as Decimal."""
    infos = _json(body).get("balance_infos")
    if not isinstance(infos, list):
        raise BadAmount("no balance in the answer")
    for b in infos:
        if isinstance(b, dict) and b.get("currency") == currency:
            return to_decimal(b.get("total_balance"))
    raise BadAmount(f"no {currency} balance returned")


def parse_deepseek(body: str) -> tuple[Decimal, str]:
    """DeepSeek: the USD balance, or the CNY one for an account kept in yuan."""
    infos = _json(body).get("balance_infos")
    if not isinstance(infos, list):
        raise BadAmount("no balance in the answer")
    have = [b.get("currency") for b in infos if isinstance(b, dict)]
    for cur in ("USD", "CNY"):
        if cur in have:
            return parse_balance(body, cur), cur
    raise BadAmount("no USD or CNY balance returned")


def parse_moonshot(body: str, currency: str) -> tuple[Decimal, str]:
    """Moonshot /v1/users/me/balance: data.available_balance (cash plus vouchers; below 0 when in debt). The global
    platform keeps USD, the China one CNY."""
    data = _json(body).get("data")
    if not isinstance(data, dict) or "available_balance" not in data:
        raise BadAmount("no balance in the answer")
    return to_decimal(data["available_balance"], allow_negative=True), currency


def parse_openrouter(body: str) -> tuple[Decimal, str]:
    """OpenRouter /api/v1/credits: credits bought minus credits used, in USD."""
    data = _json(body).get("data")
    if not isinstance(data, dict):
        raise BadAmount("no credits in the answer")
    total = to_decimal(data.get("total_credits"))
    used = to_decimal(data.get("total_usage"))
    return total - used, "USD"


def spend_today(
    day: dict[str, Any] | None, today: str, balance: Decimal, currency: str = "USD"
) -> tuple[dict[str, str], Decimal]:
    """Return (new day record, spent today). The record is stored as text so it survives JSON exactly; a record in
    another currency (the account changed) starts the count again."""
    start: Decimal | None = None
    same_cur = isinstance(day, dict) and day.get("currency", "USD") == currency
    if isinstance(day, dict) and same_cur and day.get("date") == today:
        try:
            start = to_decimal(day.get("start"), allow_negative=True)
        except BadAmount:
            start = None
    if start is None:
        start = balance
    spent = start - balance
    if spent < 0:  # topped up today: count again from the new balance
        start, spent = balance, Decimal("0")
    return {"date": today, "start": str(start), "currency": currency}, spent


def usd(d: Decimal) -> str:
    """$1,234.57 style; rounding happens here only."""
    return amount(d, "USD")


SYMBOLS = {"USD": "$", "CNY": "¥"}


def amount(d: Decimal, currency: str) -> str:
    """$1,234.57 / ¥8.10 / -$0.12 (in debt); other currencies as 12.30 EUR. Rounding happens here only."""
    q = d.quantize(CENT, rounding=ROUND_HALF_UP)
    if q.is_zero():
        q = q.copy_abs()
    sign = "-" if q < 0 else ""
    sym = SYMBOLS.get(currency)
    return f"{sign}{sym}{abs(q):,}" if sym else f"{sign}{abs(q):,} {currency}"


def usd_fine(d: Decimal) -> str:
    """Small costs (OpenCode per day) to 4 places so cents of a cent stay visible."""
    return f"${d.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):,}"
