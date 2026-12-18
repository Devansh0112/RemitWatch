"""verify_checks span (OBS, owner Arjun): attributes are exactly SPAN_ATTRS, ids and counts only."""

from __future__ import annotations

import pytest

from remitwatch import tracing
from remitwatch.extraction import Span
from remitwatch.extractor.readers import INSTRUCTIONS_VERSION
from remitwatch.extractor.service import AuditRecord, ExtractionResult
from remitwatch.verifier import core, trace
from remitwatch.verifier.models import VERIFIER_VERSION, Finding, VerifierResult
from remitwatch.verifier.registry import REGISTRY

SHA = "a" * 64


def _finding(field, rule_id, found="x", expected="y"):
    return Finding(field=field, rule_id=rule_id, expected=expected, found=found,
                   source_span=Span(start=0, end=len(found), text=found))


def _result(*findings, claim_id="CLM-0001"):
    findings = sorted(findings, key=lambda f: (f.field, f.rule_id, f.found or ""))
    return VerifierResult(claim_id=claim_id, source_sha256=SHA, verifier_version=VERIFIER_VERSION,
                          status="review" if findings else "pass", findings=list(findings))


def _extraction(instructions_version="iv-test"):
    audit = AuditRecord(source_sha256=SHA, model="fixture", instructions_version=instructions_version,
                        raw_reply=None, table_versions={}, failure=None)
    return ExtractionResult(claims=[], audit=audit)


# ---------------------------------------------------------------- span_attributes

def test_pass_attributes_are_exactly_the_allowlist():
    attrs = trace.span_attributes(_result(), rules_run=16, instructions_version="iv")
    assert set(attrs) == trace.SPAN_ATTRS
    assert attrs == {"claim_id": "CLM-0001", "stage": "verify", "status": "pass", "source_sha256": SHA,
                     "instructions_version": "iv", "verifier_version": VERIFIER_VERSION, "findings_count": 0,
                     "rule_ids": "", "rules_run": 16}


def test_review_attributes_sorted_unique_rule_ids_and_counts():
    result = _result(_finding("lines.2.paid_amount", "R-ORDER"), _finding("lines.1.paid_amount", "SPAN-MISMATCH"),
                     _finding("lines.1.adjustments.0.carc", "CODE-CARC"), _finding("lines.3.paid_amount", "R-ORDER"))
    attrs = trace.span_attributes(result, rules_run=16, instructions_version="iv")
    assert set(attrs) == trace.SPAN_ATTRS
    assert attrs["status"] == "review" and attrs["findings_count"] == 4
    assert attrs["rule_ids"] == "CODE-CARC,R-ORDER,SPAN-MISMATCH"
    assert isinstance(attrs["findings_count"], int) and isinstance(attrs["rules_run"], int)


def test_no_finding_content_in_attributes():
    canary = "SYN-Canary Testpatient"
    f = Finding(field=f"lines.1.{canary}", rule_id="CODE-PAYER", expected=f"exp {canary}", found=canary,
                source_span=Span(start=0, end=len(canary), text=canary))
    attrs = trace.span_attributes(_result(f), rules_run=16, instructions_version="iv")
    assert not any(canary in str(v) or "Canary" in str(v) for v in attrs.values())


# ---------------------------------------------------------------- traced_verify

@pytest.fixture
def traced(tmp_path, monkeypatch):
    path = tmp_path / "trace.jsonl"
    tracing.configure_tracing(path)
    calls = []

    def fake_verify(extraction, *, claim_id, page, ref, context, rules):  # no default: rules=None must be passed
        calls.append({"extraction": extraction, "claim_id": claim_id, "page": page, "ref": ref, "context": context,
                      "rules": rules})
        return fake_verify.result

    fake_verify.result = _result()
    monkeypatch.setattr(core, "verify", fake_verify)
    yield path, calls, fake_verify
    tracing.shutdown_tracing()


def _spans(path):
    tracing.shutdown_tracing()
    return tracing.read_trace(path)


def test_traced_verify_opens_one_verify_checks_span_under_the_case(traced):
    path, calls, fake = traced
    fake.result = _result(_finding("remit_date", "SPAN-MISMATCH"))
    ext, ref, ctx = _extraction(), object(), object()
    with tracing.span("pipeline.case", claim_id="CLM-0001"):
        out = trace.traced_verify(ext, claim_id="CLM-0001", page="PAGE", ref=ref, context=ctx)
    assert out is fake.result
    assert calls == [{"extraction": ext, "claim_id": "CLM-0001", "page": "PAGE", "ref": ref, "context": ctx,
                      "rules": None}]
    spans = _spans(path)
    (case,) = [s for s in spans if s["name"] == "pipeline.case"]
    (vc,) = [s for s in spans if s["name"] == "verify_checks"]
    assert vc["parent_id"] == case["span_id"] and vc["status"] == "ok"
    assert set(vc["attributes"]) == trace.SPAN_ATTRS
    assert vc["attributes"]["stage"] == "verify" and vc["attributes"]["status"] == "review"
    assert vc["attributes"]["rule_ids"] == "SPAN-MISMATCH" and vc["attributes"]["findings_count"] == 1
    assert vc["attributes"]["rules_run"] == len(REGISTRY)
    assert vc["attributes"]["instructions_version"] == "iv-test"


@pytest.mark.parametrize("routing_id", ["EXTRACT-FAILED", "DUP-CLAIM"])
def test_routing_verdicts_run_no_rules(traced, routing_id):
    path, _calls, fake = traced
    fake.result = _result(_finding("*" if routing_id == "EXTRACT-FAILED" else "claim_id", routing_id))
    trace.traced_verify(_extraction(), claim_id="CLM-0001", page="P", ref=None, context=None)
    (vc,) = [s for s in _spans(path) if s["name"] == "verify_checks"]
    assert vc["attributes"]["rules_run"] == 0 and vc["attributes"]["rule_ids"] == routing_id


def test_pass_verdict_span(traced):
    path, _calls, _fake = traced
    assert trace.traced_verify(_extraction(INSTRUCTIONS_VERSION), claim_id="CLM-0001", page="P", ref=None,
                               context=None).status == "pass"
    (vc,) = [s for s in _spans(path) if s["name"] == "verify_checks"]
    assert vc["attributes"]["status"] == "pass" and vc["attributes"]["findings_count"] == 0
    assert vc["attributes"]["instructions_version"] == INSTRUCTIONS_VERSION


def test_a_failing_verify_marks_the_span_and_re_raises(traced, monkeypatch):
    path, _calls, _fake = traced

    def boom(*a, **k):
        raise RuntimeError("verify broke")

    monkeypatch.setattr(core, "verify", boom)
    with pytest.raises(RuntimeError):
        trace.traced_verify(_extraction(), claim_id="CLM-0001", page="P", ref=None, context=None)
    (vc,) = [s for s in _spans(path) if s["name"] == "verify_checks"]
    assert vc["status"] == "error"
    assert set(vc["attributes"]) - {"error.type", "error.message"} == {"claim_id", "stage"}


def test_tracing_disabled_still_returns_the_verdict(monkeypatch):
    tracing.shutdown_tracing()
    result = _result()
    monkeypatch.setattr(core, "verify", lambda *a, **k: result)
    assert trace.traced_verify(_extraction(), claim_id="CLM-0001", page="P", ref=None, context=None) is result


def test_trace_imports_extraction_service_for_annotations_only():
    # C->A review #7 (BACKLOG V1-2 AC3): the type is needed only in an annotation, so the import sits under
    # `if TYPE_CHECKING:` and is never executed. core.py/routing.py need it for the PLAN contract signature.
    import ast
    from pathlib import Path

    tree = ast.parse((Path(__file__).resolve().parent.parent / "remitwatch/verifier/trace.py").read_text())
    runtime = {n.module for n in tree.body if isinstance(n, ast.ImportFrom)}
    assert "remitwatch.extractor.service" not in runtime
