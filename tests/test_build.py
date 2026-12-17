"""build_and_assemble BUILDS; the hold decision for each old hold case is now a verifier finding (V1-AC5 parity).

Each moved hold test keeps its name and asserts both halves: what extraction builds, and the rule id that sends the
remittance to review.
"""

from decimal import Decimal

from remitwatch.extraction import Span
from remitwatch.extractor.build import build_and_assemble, prove
from remitwatch.verifier import codes, spans
from tests.oracle_fixtures import oracle, page, proofs, quote_on
from tests.test_verifier_spans import REF, ids, run


def _review(result, n):
    return next(r for r in result.remittance.lines_in_review if r.line_number == n)


def test_prove_returns_span_and_parsed_value():
    src = page("CLM-0001")
    data = prove(oracle("CLM-0001").lines[0].paid_amount, "money", src)
    assert str(data["value"]) == "67.00"
    assert Span.model_validate(data["proof"]).verify(src)


def test_prove_leaves_out_the_proof_when_the_quote_is_not_on_its_line():
    qv = quote_on(page("CLM-0001"), "L01", "67.00")
    assert prove(qv, "money", page("CLM-0001")) == {"value": Decimal("67.00")}


def test_oracle_clm_0001_assembles_clean(golden_remits):
    result = build_and_assemble(oracle("CLM-0001"), page("CLM-0001"), REF)
    assert result.header_problems == []
    assert result.remittance.lines_in_review == []
    assert result.remittance.to_plain() == golden_remits["CLM-0001"]


def test_all_proofs_are_spans():
    result = build_and_assemble(oracle("CLM-0008"), page("CLM-0008"), REF)
    found = proofs(result.remittance)
    assert found and all(isinstance(p, Span) for p in found)


def test_wrong_quote_sends_line_to_review():
    claim = oracle("CLM-0008")
    paid = claim.lines[1].paid_amount
    claim.lines[1].paid_amount = quote_on(page("CLM-0008"), paid.quote.line, "76.00", "76.00")
    result = build_and_assemble(claim, page("CLM-0008"), REF)
    assert [l.line_number for l in result.remittance.lines] == [1]  # built without a proof: schema problem
    assert any(p.startswith("paid_amount.proof") for p in _review(result, 2).problems)
    assert ids(run(spans.span_not_found, claim, "CLM-0008")) == [("lines.2.paid_amount", "SPAN-NOT-FOUND")]


def test_value_disagrees_with_quote():
    claim = oracle("CLM-0001")
    billed = claim.lines[0].billed_amount
    claim.lines[0].paid_amount = quote_on(page("CLM-0001"), billed.quote.line, billed.quote.text, "67.00",
                                          billed.quote.occurrence)
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance.lines_in_review == []  # extraction no longer decides agreement
    assert ids(run(spans.span_mismatch, claim, "CLM-0001")) == [("lines.1.paid_amount", "SPAN-MISMATCH")]


def test_unparseable_value():
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.value = "abc"
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance.lines == []
    assert _review(result, 1).problems
    assert ids(run(spans.span_mismatch, claim, "CLM-0001")) == [("lines.1.paid_amount", "SPAN-MISMATCH")]


def test_unknown_payer_sends_whole_remittance():
    claim = oracle("CLM-0001")
    line = claim.payer_name.quote.line
    claim.payer_name = quote_on(page("CLM-0001"), line, "NORTHWIND", "NORTHWIND")
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance is None
    assert any(p.startswith("payer_id") for p in result.header_problems)
    assert [(f.field, f.rule_id, f.found) for f in run(codes.code_payer, claim, "CLM-0001")] == [
        ("payer_id", "CODE-PAYER", "NORTHWIND")]


def test_missing_claim_id_quote():
    claim = oracle("CLM-0001")
    claim.claim_id.quote.line = "L01"
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance is None
    assert any(p.startswith("claim_id.proof") for p in result.header_problems)
    assert ids(run(spans.span_not_found, claim, "CLM-0001")) == [("claim_id", "SPAN-NOT-FOUND")]


def test_adjustment_split_across_lines_is_built_and_left_to_the_verifier():
    claim = oracle("CLM-0007")
    a0, a1 = claim.lines[0].adjustments
    a0.carc, a1.carc = a1.carc, a0.carc
    result = build_and_assemble(claim, page("CLM-0007"), REF)
    assert result.remittance.lines_in_review == []
    assert len(run(spans.span_adj_line, claim, "CLM-0007")) == 2


def test_blank_allowed_passes():
    claim = oracle("CLM-0019")
    assert claim.lines[0].allowed_amount is None
    result = build_and_assemble(claim, page("CLM-0019"), REF)
    assert result.remittance.to_plain().lines[0].allowed_amount is None


def test_lines_numbered_in_page_order(golden_remits):
    result = build_and_assemble(oracle("CLM-0008"), page("CLM-0008"), REF)
    assert [l.line_number for l in result.remittance.lines] == [1, 2]
    assert result.remittance.to_plain() == golden_remits["CLM-0008"]
