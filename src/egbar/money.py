"""DeepSeek balance maths (MONEY_RULES, display only but exact): Decimal end to end, no float anywhere.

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


def to_decimal(v: Any) -> Decimal:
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
    if d < 0:
        raise BadAmount("negative balance")
    if d > MAX_BALANCE:
        raise BadAmount("balance too large to be real")
    if d.as_tuple().exponent < -8:  # type: ignore[operator]
        raise BadAmount("too many decimal places")
    return d


def parse_balance(body: str, currency: str = "USD") -> Decimal:
    """USD total_balance from DeepSeek's /user/balance answer. Floats in the JSON are parsed as Decimal."""
    try:
        d = json.loads(body, parse_float=Decimal)
    except ValueError as e:
        raise BadAmount("unreadable answer") from e
    infos = d.get("balance_infos") if isinstance(d, dict) else None
    if not isinstance(infos, list):
        raise BadAmount("no balance in the answer")
    for b in infos:
        if isinstance(b, dict) and b.get("currency") == currency:
            return to_decimal(b.get("total_balance"))
    raise BadAmount(f"no {currency} balance returned")


def spend_today(day: dict[str, Any] | None, today: str, balance: Decimal) -> tuple[dict[str, str], Decimal]:
    """Return (new day record, spent today). The record is stored as text so it survives JSON exactly."""
    start: Decimal | None = None
    if isinstance(day, dict) and day.get("date") == today:
        try:
            start = to_decimal(day.get("start"))
        except BadAmount:
            start = None
    if start is None:
        start = balance
    spent = start - balance
    if spent < 0:  # topped up today: count again from the new balance
        start, spent = balance, Decimal("0")
    return {"date": today, "start": str(start)}, spent


def usd(d: Decimal) -> str:
    """$1,234.57 style; rounding happens here only."""
    return f"${d.quantize(CENT, rounding=ROUND_HALF_UP):,}"


def usd_fine(d: Decimal) -> str:
    """Small costs (OpenCode per day) to 4 places so cents of a cent stay visible."""
    return f"${d.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):,}"
