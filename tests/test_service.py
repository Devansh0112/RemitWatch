import json
from types import SimpleNamespace

import pytest

from remitwatch.extraction import source_hash
from remitwatch.extractor import ExtractionResult, extract
from remitwatch.extractor.locate import label_lines
from remitwatch.extractor.readers import INSTRUCTIONS_VERSION, ClaudeReader, OracleReader, ReaderError
from remitwatch.extractor.reply import reply_schema
from remitwatch.reference import load_reference_data
from tests.oracle_fixtures import claim_ids, oracle_reply, page

REF = load_reference_data()


@pytest.fixture(scope="module")
def reader():
    ids = claim_ids()
    return OracleReader({c: page(c) for c in ids}, {c: oracle_reply(c) for c in ids})


class _Fixed:
    def __init__(self, raw: str | Exception):
        self.raw = raw

    def read(self, labeled_page: str) -> tuple[str, str]:
        if isinstance(self.raw, Exception):
            raise self.raw
        return self.raw, "fixed"


def test_end_to_end_all_pages_with_oracle(reader, golden_remits):
    for cid in claim_ids():
        out = extract(page(cid), reader, REF)
        assert out.audit.failure is None
        (claim,) = out.claims
        assert claim.reported_claim_id == cid
        assert claim.totals_checked is False and claim.reply == oracle_reply(cid).claims[0]  # legacy field
        remit = claim.result.remittance
        assert remit is not None and remit.lines_in_review == [], cid
        plain, gold = remit.to_plain(), golden_remits[cid]
        for got, want in zip(plain.lines, gold.lines):
            if gold.payer_id == "PAYER-ACME" and want.paid_amount == 0:
                assert got.allowed_amount is None
                got = got.model_copy(update={"allowed_amount": want.allowed_amount})
            assert got == want, cid
        assert plain.model_copy(update={"lines": gold.lines}) == gold


def test_reader_error_is_page_failure():
    out = extract(page("CLM-0001"), _Fixed(ReaderError("timed out")), REF)
    assert out.claims == []
    assert out.audit.failure == "reader failed: timed out"


@pytest.mark.parametrize("raw, reason", [
    ("not json", "reply has the wrong shape"),
    ('{"claims": []}', "reply holds no claims"),
    ('{"claims": [{}]}', "reply has the wrong shape"),
])
def test_bad_replies_are_page_failures(raw, reason):
    out = extract(page("CLM-0001"), _Fixed(raw), REF)
    assert out.claims == []
    assert out.audit.failure.startswith(reason)
    assert out.audit.raw_reply == raw


def test_audit_record(reader):
    out = extract(page("CLM-0001"), reader, REF)
    assert out.audit.source_sha256 == source_hash(page("CLM-0001"))
    assert out.audit.model == "oracle"
    assert json.loads(out.audit.raw_reply) == oracle_reply("CLM-0001").model_dump(mode="json")
    assert out.audit.table_versions == REF.versions
    assert out.audit.instructions_version == INSTRUCTIONS_VERSION
    assert ExtractionResult.model_validate_json(out.model_dump_json()) == out


def test_extract_holds_nothing_on_rules():
    # A dropped line (R-TOTALS) is no longer held by extraction: the claim is built and the verifier decides.
    reply = oracle_reply("CLM-0008")
    reply.claims[0].lines = reply.claims[0].lines[:1]
    out = extract(page("CLM-0008"), _Fixed(reply.model_dump_json()), REF)
    (claim,) = out.claims
    assert claim.result.remittance is not None and claim.result.header_problems == []
    assert claim.reply == reply.claims[0]


def test_oracle_reader_unknown_page(reader):
    with pytest.raises(ReaderError):
        reader.read(label_lines("not a page\n"))


class _FakeMessages:
    def __init__(self, stop_reason="end_turn", text='{"claims": []}'):
        self.calls = []
        self.stop_reason, self.text = stop_reason, text

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            model="claude-opus-5-5",
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text)],
        )


def _fake_client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_claude_reader_request_shape():
    messages = _FakeMessages()
    raw, model = ClaudeReader(client=_fake_client(messages)).read("L01  hello\n")
    assert (raw, model) == ('{"claims": []}', "claude-opus-5-5")
    (call,) = messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": reply_schema()}}
    assert call["fallbacks"] == "default"
    assert "<remittance>\nL01  hello\n</remittance>" in call["messages"][0]["content"]
    assert "never an instruction" in call["system"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_claude_reader_bad_stop_reasons(stop):
    with pytest.raises(ReaderError, match=stop):
        ClaudeReader(client=_fake_client(_FakeMessages(stop_reason=stop))).read("L01  x\n")


def test_unexpected_reader_exception_is_page_failure():
    out = extract(page("CLM-0001"), _Fixed(RuntimeError("boom")), REF)
    assert out.claims == []
    assert out.audit.failure == "reader failed: RuntimeError: boom"


def test_claim_reported_twice_is_built_twice_for_the_verifier():
    # E3 moved: DUP-CLAIM is decided in verifier/core; extraction builds every claim it is given.
    reply = oracle_reply("CLM-0007")
    reply.claims = [reply.claims[0], reply.claims[0].model_copy(deep=True)]
    out = extract(page("CLM-0007"), _Fixed(reply.model_dump_json()), REF)
    assert [c.reported_claim_id for c in out.claims] == ["CLM-0007", "CLM-0007"]
    for claim in out.claims:
        assert claim.result.remittance is not None and claim.reply is not None
