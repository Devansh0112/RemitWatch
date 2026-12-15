from remitwatch.extraction import Span
from remitwatch.extractor.build import build_and_assemble, prove
from remitwatch.reference import load_reference_data
from tests.oracle_fixtures import oracle, page, proofs, quote_on

REF = load_reference_data()


def _review(result, n):
    return next(r for r in result.remittance.lines_in_review if r.line_number == n)


def test_prove_returns_span_and_parsed_value():
    src = page("CLM-0001")
    data, problem = prove(oracle("CLM-0001").lines[0].paid_amount, "money", src, "paid_amount")
    assert problem is None
    assert str(data["value"]) == "67.00"
    assert Span.model_validate(data["proof"]).verify(src)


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
    assert [l.line_number for l in result.remittance.lines] == [1]
    assert any("paid_amount: quote '76.00' not found on" in p for p in _review(result, 2).problems)


def test_value_disagrees_with_quote():
    claim = oracle("CLM-0001")
    billed = claim.lines[0].billed_amount
    claim.lines[0].paid_amount = quote_on(page("CLM-0001"), billed.quote.line, billed.quote.text, "67.00",
                                          billed.quote.occurrence)
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert any("does not match quote" in p for p in _review(result, 1).problems)


def test_unparseable_value():
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.value = "abc"
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance.lines == []
    assert _review(result, 1).problems


def test_unknown_payer_sends_whole_remittance():
    claim = oracle("CLM-0001")
    line = claim.payer_name.quote.line
    claim.payer_name = quote_on(page("CLM-0001"), line, "NORTHWIND", "NORTHWIND")
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance is None
    assert any("unknown payer name 'NORTHWIND'" in p for p in result.header_problems)


def test_missing_claim_id_quote():
    claim = oracle("CLM-0001")
    claim.claim_id.quote.line = "L01"
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert result.remittance is None
    assert any(p.startswith("claim_id: quote 'CLM-0001' not found on L01") for p in result.header_problems)


def test_blank_allowed_passes():
    claim = oracle("CLM-0019")
    assert claim.lines[0].allowed_amount is None
    result = build_and_assemble(claim, page("CLM-0019"), REF)
    assert result.remittance.to_plain().lines[0].allowed_amount is None


def test_lines_numbered_in_page_order(golden_remits):
    result = build_and_assemble(oracle("CLM-0008"), page("CLM-0008"), REF)
    assert [l.line_number for l in result.remittance.lines] == [1, 2]
    assert result.remittance.to_plain() == golden_remits["CLM-0008"]
