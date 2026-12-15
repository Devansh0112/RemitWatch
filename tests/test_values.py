from datetime import date
from decimal import Decimal

from remitwatch.extractor.values import agrees, parse_date, parse_money


def test_parse_money():
    assert parse_money("$1,450.00") == Decimal("1450.00")
    assert parse_money(" 67.00 ") == Decimal("67.00")
    assert parse_money("0") == Decimal("0")
    for bad in ["abc", "1.234", "", "$", "1e3", "NaN"]:
        assert parse_money(bad) is None


def test_parse_date_formats():
    for q in ["11/03/2025", "03-Nov-2025", "2025-11-03"]:
        assert parse_date(q) == date(2025, 11, 3)
    assert parse_date("13/45/2025") is None
    assert parse_date("") is None


def test_agrees_money():
    assert agrees("money", "1450.00", "1,450.00")
    assert agrees("money", "150.00", "$150.00")
    assert not agrees("money", "67.00", "76.00")
    assert not agrees("money", "abc", "abc")


def test_agrees_date():
    assert agrees("date", "2025-11-03", "03-Nov-2025")
    assert not agrees("date", "2025-11-03", "13/45/2025")
    assert not agrees("date", "not a date", "11/03/2025")


def test_agrees_text():
    assert agrees("text", "CO", "CO")
    assert not agrees("text", "CO", "PR")


def test_compact_service_dates_are_not_remit_dates():
    # MMDDYY is how service dates print; no layout prints a remit date that way
    assert parse_date("111625") is None
    assert not agrees("date", "2025-11-16", "111625")
