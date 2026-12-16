"""DeepSeek money maths (MONEY_RULES): Decimal only, exact, malformed amounts refused."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from egbar import money


def body(*infos: dict[str, object]) -> str:
    return json.dumps({"is_available": True, "balance_infos": list(infos)})


def test_balance_is_decimal_and_exact() -> None:
    d = money.parse_balance(
        body({"currency": "CNY", "total_balance": "99.00"}, {"currency": "USD", "total_balance": "4.53"})
    )
    assert d == Decimal("4.53")
    assert type(d) is Decimal


def test_json_number_is_parsed_as_decimal_not_float() -> None:
    raw = '{"balance_infos":[{"currency":"USD","total_balance":0.1}]}'
    d = money.parse_balance(raw)
    assert d == Decimal("0.1")  # float 0.1 would be 0.1000000000000000055...
    assert type(d) is Decimal


def test_negative_zero_shows_as_zero() -> None:
    d = money.parse_balance(body({"currency": "USD", "total_balance": "-0.00"}))
    assert money.usd(d) == "$0.00"


@pytest.mark.parametrize(
    ("amount", "reason"),
    [
        ("abc", "not a number"),
        ("-1.00", "negative"),
        ("1e12", "too large"),
        ("1.123456789", "decimal places"),
        ("NaN", "finite"),
        ("Infinity", "finite"),
        (None, "not a number"),
        (True, "never float"),
    ],
)
def test_malformed_amounts_are_refused_for_the_right_reason(amount: object, reason: str) -> None:
    with pytest.raises(money.BadAmount, match=reason):
        money.parse_balance(body({"currency": "USD", "total_balance": amount}))


def test_python_float_is_refused() -> None:
    with pytest.raises(money.BadAmount, match="never float"):
        money.to_decimal(0.5)


def test_wrong_or_missing_currency() -> None:
    with pytest.raises(money.BadAmount, match="no USD balance"):
        money.parse_balance(body({"currency": "CNY", "total_balance": "5"}))
    with pytest.raises(money.BadAmount, match="no balance"):
        money.parse_balance('{"balance_infos": "nope"}')
    with pytest.raises(money.BadAmount, match="unreadable"):
        money.parse_balance("<html>")


def test_spend_today_counts_down_and_restarts_after_top_up() -> None:
    day, spent = money.spend_today(None, "2026-12-10", Decimal("10.00"))
    assert spent == Decimal("0") and day == {"date": "2026-12-10", "start": "10.00", "currency": "USD"}
    day, spent = money.spend_today(day, "2026-12-10", Decimal("9.37"))
    assert spent == Decimal("0.63")
    day, spent = money.spend_today(day, "2026-12-10", Decimal("20.00"))  # topped up mid-day
    assert spent == Decimal("0") and day["start"] == "20.00"
    day, spent = money.spend_today(day, "2026-12-10", Decimal("19.99"))
    assert spent == Decimal("0.01")
    day, spent = money.spend_today(day, "2026-12-11", Decimal("19.99"))  # new day starts from zero
    assert spent == Decimal("0")
    assert all(type(x) is Decimal for x in (spent,))


def test_spend_today_ignores_a_corrupt_day_record() -> None:
    day, spent = money.spend_today({"date": "2026-12-10", "start": "garbage"}, "2026-12-10", Decimal("3"))
    assert spent == Decimal("0") and day["start"] == "3"


def test_display_rounding_is_half_up_once() -> None:
    assert money.usd(Decimal("0.005")) == "$0.01"
    assert money.usd(Decimal("1234.565")) == "$1,234.57"
    assert money.usd_fine(Decimal("0.0115783")) == "$0.0116"


def test_spend_today_restarts_when_the_currency_changes_and_handles_debt() -> None:
    day = {"date": "2026-12-10", "start": "10.00"}  # an older record without a currency counts as USD
    day, spent = money.spend_today(day, "2026-12-10", Decimal("9.00"))
    assert spent == Decimal("1.00")
    day, spent = money.spend_today(day, "2026-12-10", Decimal("70.00"), "CNY")  # the account is kept in yuan now
    assert spent == Decimal("0") and day == {"date": "2026-12-10", "start": "70.00", "currency": "CNY"}
    day, spent = money.spend_today({"date": "2026-12-10", "start": "0.25"}, "2026-12-10", Decimal("-0.75"))
    assert spent == Decimal("1.00") and day["start"] == "0.25"  # in debt (Moonshot): still exact


@pytest.mark.parametrize(
    ("d", "cur", "shown"),
    [
        (Decimal("1234.565"), "USD", "$1,234.57"),
        (Decimal("8.1"), "CNY", "¥8.10"),
        (Decimal("-0.12"), "USD", "-$0.12"),
        (Decimal("-0.001"), "USD", "$0.00"),
        (Decimal("12.3"), "EUR", "12.30 EUR"),
    ],
)
def test_amount_formats_once_with_the_currency(d: Decimal, cur: str, shown: str) -> None:
    assert money.amount(d, cur) == shown


def test_other_providers_parse_exactly() -> None:
    assert money.parse_deepseek(body({"currency": "CNY", "total_balance": "20.50"})) == (Decimal("20.50"), "CNY")
    assert money.parse_moonshot('{"data": {"available_balance": -1.25}}', "CNY") == (Decimal("-1.25"), "CNY")
    total = '{"data": {"total_credits": 10.1, "total_usage": 0.2}}'
    assert money.parse_openrouter(total) == (Decimal("9.9"), "USD")  # 10.1 - 0.2 exact, not 9.899999
    with pytest.raises(money.BadAmount):
        money.parse_openrouter('{"data": {"total_credits": "x", "total_usage": 1}}')
    with pytest.raises(money.BadAmount, match="no balance"):
        money.parse_moonshot('{"data": {}}', "USD")
    with pytest.raises(money.BadAmount, match="negative"):
        money.parse_openrouter('{"data": {"total_credits": -1, "total_usage": 0}}')
