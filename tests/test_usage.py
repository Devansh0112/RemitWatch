from decimal import Decimal

import pytest

from remitwatch.llm.types import Usage
from remitwatch.llm.usage import MeteredClient, UsageLedger, load_prices
from tests.eval_fixtures import FakeClient

PRICES = {"source": "x", "retrieved": "2026-01-01",
          "models": {"m": {"input_per_mtok": 4, "output_per_mtok": 20}, "n": {"input_per_mtok": None, "output_per_mtok": None}}}


def test_ledger_totals():
    led = UsageLedger()
    led.record("extract", "m", Usage(input_tokens=10, output_tokens=2))
    led.record("extract", "m", Usage(input_tokens=5, output_tokens=1))
    led.record("explain", "m", Usage(input_tokens=7, output_tokens=3))
    assert led.totals() == {"extract": Usage(input_tokens=15, output_tokens=3),
                            "explain": Usage(input_tokens=7, output_tokens=3)}
    assert led.calls == 3


def test_cost_table_math():
    led = UsageLedger()
    led.record("extract", "m", Usage(input_tokens=1000, output_tokens=500))
    # 1000 * 4 / 1e6 + 500 * 20 / 1e6 = 0.004 + 0.010
    assert led.cost_usd(PRICES) == Decimal("0.014")


def test_cost_zero_tokens_is_zero_and_unpriced_is_none():
    led = UsageLedger()
    led.record("extract", "n", Usage())
    assert led.cost_usd(PRICES) == Decimal("0")
    led.record("extract", "n", Usage(input_tokens=1))
    assert led.cost_usd(PRICES) is None
    led2 = UsageLedger()
    led2.record("extract", "unknown-model", Usage(output_tokens=1))
    assert led2.cost_usd(PRICES) is None


def test_metered_client_records_after_response():
    led = UsageLedger()
    inner = FakeClient(model="m", usage=Usage(input_tokens=3, output_tokens=4))
    from tests.test_llm_replay import _req

    MeteredClient(inner, led).complete(_req())
    assert led.totals()["extract"] == Usage(input_tokens=3, output_tokens=4)


def test_prices_have_source():
    prices = load_prices()
    assert prices["source"].startswith("https://")
    assert len(prices["retrieved"]) == 10
    p = prices["models"]["claude-opus-5-5"]
    assert set(p) >= {"input_per_mtok", "output_per_mtok"}
    for v in (p["input_per_mtok"], p["output_per_mtok"]):
        assert v is None or v > 0
