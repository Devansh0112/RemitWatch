import pytest
from pydantic import ValidationError

from remitwatch.extractor.reply import ModelReply, reply_schema


def _qv(value, text=None, line="L01", occurrence=1):
    return {"value": value, "quote": {"text": text or value, "line": line, "occurrence": occurrence}}


ONE = {
    "claims": [
        {
            "claim_id": _qv("CLM-0001"),
            "payer_name": _qv("NORTHWIND HEALTH"),
            "remit_date": _qv("2025-11-03", "11/03/2025"),
            "payer_claim_control_number": None,
            "total_billed": _qv("150.00"),
            "total_paid": None,
            "lines": [
                {
                    "cpt": _qv("99213"),
                    "billed_amount": _qv("150.00"),
                    "allowed_amount": None,
                    "paid_amount": _qv("67.00"),
                    "adjustments": [
                        {"group_code": _qv("CO"), "carc": _qv("45"), "amount": _qv("58.00")}
                    ],
                    "rarcs": [_qv("M80")],
                }
            ],
        }
    ]
}


def test_reply_round_trips_json():
    reply = ModelReply.model_validate(ONE)
    assert ModelReply.model_validate_json(reply.model_dump_json()) == reply


def test_reply_rejects_extra_field():
    bad = {"claims": [{**ONE["claims"][0], "patient_name": _qv("SYN-X")}]}
    with pytest.raises(ValidationError):
        ModelReply.model_validate(bad)


def test_reply_requires_every_field():
    bad = {"claims": [{k: v for k, v in ONE["claims"][0].items() if k != "total_paid"}]}
    with pytest.raises(ValidationError):
        ModelReply.model_validate(bad)


def _objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for v in node.values():
            yield from _objects(v)
    elif isinstance(node, list):
        for v in node:
            yield from _objects(v)


def test_schema_is_strict():
    objs = list(_objects(reply_schema()))
    assert len(objs) >= 6
    for obj in objs:
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])
