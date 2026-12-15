"""Does an extracted value say the same thing as the text it was quoted from."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

_MONEY = re.compile(r"^-?\d+(\.\d{1,2})?$")
# Remit date formats only. MMDDYY is how service dates print, so it is not accepted:
# a service date must never prove a remit date.
_DATE_FORMATS = ("%m/%d/%Y", "%d-%b-%Y", "%Y-%m-%d")

Kind = Literal["money", "date", "text"]


def parse_money(text: str) -> Decimal | None:
    cleaned = text.strip().replace("$", "").replace(",", "")
    if not _MONEY.match(cleaned):
        return None
    return Decimal(cleaned)


def parse_date(text: str) -> date | None:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def agrees(kind: Kind, value: str, quote: str) -> bool:
    if kind == "money":
        v, q = parse_money(value), parse_money(quote)
        return v is not None and q is not None and v == q
    if kind == "date":
        v, q = _iso(value), parse_date(quote)
        return v is not None and q is not None and v == q
    return value == quote
