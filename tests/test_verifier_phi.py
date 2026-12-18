"""PHI canary through the verifier's outputs (owner Arjun; non-negotiable 5).

The D9 canary is planted in every Finding field (field, found, expected, source_span text). Each test first proves
the scanner sees the raw finding (positive control), then that the channel written to disk has 0 hits.
Channels: trace (verify_checks span) here; review queue once verifier/rules lands; evals/latest.md is checked by
verifier/eval (Ben) on the integration branch.
"""

from __future__ import annotations

import pytest

from remitwatch import phi_scan, tracing
from remitwatch.extraction import Span
from remitwatch.verifier import codes, core, spans, trace
from remitwatch.verifier.models import VERIFIER_VERSION, Finding, VerifierResult, finding_key
from remitwatch.verifier.review_queue import ReviewQueue
from tests.oracle_fixtures import oracle, page, quote_on
from tests.test_verifier_spans import rule_input
from tests.test_verifier_trace import _extraction

C = phi_scan.CANARY
CANARY_TEXT = f"Patient: {C['name']} DOB: {C['dob']} Member ID: {C['member_id']} {C['address']} {C['phone']}"


def _canary_result(*, in_field: bool = True) -> VerifierResult:
    # `field` is a code-built dotted path by contract; the canary goes there only for the trace, which never
    # emits field at all. The queue redacts found/expected/span text (PLAN section 2), not field.
    findings = [
        Finding(field=f"lines.1.{C['member_id']}" if in_field else "lines.1.paid_amount", rule_id="CODE-PAYER", expected=CANARY_TEXT, found=CANARY_TEXT,
                source_span=Span(start=0, end=len(CANARY_TEXT), text=CANARY_TEXT)),
        Finding(field="payer_id", rule_id="SPAN-MISMATCH", expected=C["phone"], found=C["name"], source_span=None),
    ]
    return VerifierResult(claim_id="CLM-0001", source_sha256="b" * 64, verifier_version=VERIFIER_VERSION,
                          status="review", findings=sorted(findings, key=finding_key))


def _bare_token_result() -> VerifierResult:
    """A bare canary surname: the redactor does not know it (only SYN- and labelled forms), the scanner does.

    So this case fails if the span allowlist ever lets finding text through, even with redaction behind it.
    """
    bare = C["name"].split()[-1]
    finding = Finding(field="payer_id", rule_id="CODE-PAYER", expected=bare, found=bare,
                      source_span=Span(start=3, end=3 + len(bare), text=bare))
    return VerifierResult(claim_id="CLM-0001", source_sha256="d" * 64, verifier_version=VERIFIER_VERSION,
                          status="review", findings=[finding])


def _real_rule_result() -> VerifierResult:
    """Findings from the real SPAN-*/CODE-* rules on a reply whose payer name is the canary patient's name."""
    src = page("CLM-0001").replace("NORTHWIND HEALTH", C["name"].ljust(len("NORTHWIND HEALTH")), 1)
    claim = oracle("CLM-0001")
    claim.payer_name = quote_on(src, claim.payer_name.quote.line, C["name"])
    inp = rule_input(claim, src)
    findings = [f for rule in (spans.span_missing, spans.span_not_found, spans.span_mismatch, spans.span_offset,
                               spans.span_adj_line, codes.code_carc, codes.code_rarc, codes.code_group,
                               codes.code_payer) for f in rule(inp)]
    assert [(f.field, f.rule_id, f.found) for f in findings] == [("payer_id", "CODE-PAYER", C["name"])]
    return VerifierResult(claim_id="CLM-0001", source_sha256="c" * 64, verifier_version=VERIFIER_VERSION,
                          status="review", findings=sorted(findings, key=finding_key))


@pytest.mark.parametrize("make", [_canary_result, _bare_token_result, _real_rule_result])
def test_positive_control_the_scanner_sees_the_raw_findings(make):
    assert phi_scan.scan_run([], [make().model_dump_json()]) != []


@pytest.mark.parametrize("make", [_canary_result, _bare_token_result, _real_rule_result])
def test_trace_holds_no_phi(tmp_path, monkeypatch, make):
    result = make()
    monkeypatch.setattr(core, "verify", lambda *a, **k: result)
    path = tmp_path / "trace.jsonl"
    tracing.configure_tracing(path)
    try:
        with tracing.span("pipeline.case", claim_id="CLM-0001"):
            assert trace.traced_verify(_extraction(), claim_id="CLM-0001", page=CANARY_TEXT, ref=None,
                                       context=None) is result
    finally:
        tracing.shutdown_tracing()
    spans_written = tracing.read_trace(path)
    assert [s["name"] for s in spans_written] == ["verify_checks", "pipeline.case"]
    assert phi_scan.scan_run([path], []) == []


# Not _bare_token_result: the queue redacts with redact.redact_text, which by design knows only SYN- and labelled
# forms; a bare name in the queue file is a scanner hit (gate FAIL), see docs/design/tracing-and-redaction.md.
def _canary_result_code_field() -> VerifierResult:
    return _canary_result(in_field=False)


@pytest.mark.parametrize("make", [_canary_result_code_field, _real_rule_result])
def test_review_queue_holds_no_phi(tmp_path, make):
    queue = ReviewQueue(tmp_path / "review_queue.jsonl")
    try:
        added = queue.add(make())
    except NotImplementedError:
        pytest.skip("review_queue is a contract stub on this branch (verifier/rules implements it)")
    assert added is True
    assert phi_scan.scan_run([queue.path], []) == []
