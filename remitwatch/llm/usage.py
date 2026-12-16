"""Token metering and cost (PLAN 3.1, "Usage/cost").

Cost uses only prices.json, which names its source. A model with tokens but no sourced price makes
the whole cost None (reported blank with note `price_unsourced`), never a guess.
"""

from __future__ import annotations

import json
from decimal import Decimal
from importlib import resources

from remitwatch.llm.types import LLMClient, LLMRequest, LLMResponse, Purpose, Usage

_MTOK = Decimal(1_000_000)


class UsageLedger:
    def __init__(self) -> None:
        self._rows: list[tuple[Purpose, str, Usage]] = []

    @property
    def calls(self) -> int:
        return len(self._rows)

    def record(self, purpose: Purpose, model: str, usage: Usage) -> None:
        self._rows.append((purpose, model, usage))

    def totals(self) -> dict[Purpose, Usage]:
        out: dict[Purpose, Usage] = {}
        for purpose, _, u in self._rows:
            t = out.get(purpose, Usage())
            out[purpose] = Usage(input_tokens=t.input_tokens + u.input_tokens,
                                 output_tokens=t.output_tokens + u.output_tokens)
        return out

    def cost_usd(self, prices: dict) -> Decimal | None:
        total = Decimal(0)
        table = prices.get("models", {})
        for _, model, u in self._rows:
            if u.input_tokens == 0 and u.output_tokens == 0:
                continue
            price = table.get(model)
            if price is None or price.get("input_per_mtok") is None or price.get("output_per_mtok") is None:
                return None
            total += (Decimal(u.input_tokens) * Decimal(str(price["input_per_mtok"]))
                      + Decimal(u.output_tokens) * Decimal(str(price["output_per_mtok"]))) / _MTOK
        return total


class MeteredClient:
    def __init__(self, inner: LLMClient, ledger: UsageLedger) -> None:
        self._inner = inner
        self._ledger = ledger

    def complete(self, request: LLMRequest) -> LLMResponse:
        response = self._inner.complete(request)
        self._ledger.record(request.purpose, response.model, response.usage)
        return response


def load_prices() -> dict:
    text = resources.files("remitwatch.llm").joinpath("prices.json").read_text(encoding="utf-8")
    return json.loads(text)
