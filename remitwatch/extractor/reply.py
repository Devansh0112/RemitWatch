"""The shape of the model's reply.

Every field is required and no extra field is allowed, so the JSON schema is
valid for strict structured output. Values are strings: dates as YYYY-MM-DD,
money as a plain decimal such as 150.00. A value the page does not print is
null. Code, not the model, turns strings into dates and decimals.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Quote(_Reply):
    text: str
    line: str
    occurrence: int  # 1-based; checked in code, not in the schema


class QuotedValue(_Reply):
    value: str
    quote: Quote


class ReplyAdjustment(_Reply):
    group_code: QuotedValue
    carc: QuotedValue
    amount: QuotedValue


class ReplyLine(_Reply):
    cpt: QuotedValue
    billed_amount: QuotedValue
    allowed_amount: QuotedValue | None
    paid_amount: QuotedValue
    adjustments: list[ReplyAdjustment]
    rarcs: list[QuotedValue]


class ReplyClaim(_Reply):
    claim_id: QuotedValue
    payer_name: QuotedValue
    remit_date: QuotedValue
    payer_claim_control_number: QuotedValue | None
    total_billed: QuotedValue | None
    total_paid: QuotedValue | None
    lines: list[ReplyLine]


class ModelReply(_Reply):
    claims: list[ReplyClaim]


def reply_schema() -> dict:
    return ModelReply.model_json_schema()
