"""Verifier contracts (PLAN section 2): signatures only.

Pins names, parameter kinds, defaults and annotations (as strings), model field names and order, RULE_IDS,
SPAN_ATTRS, the REGISTRY keys and the function each key points at. It never calls a stub body and never asserts
NotImplementedError (Gate 1 lesson): owners replace bodies freely, signatures stay frozen.
"""

from __future__ import annotations

import dataclasses
import inspect
import typing
from datetime import date

import pytest
from pydantic import ValidationError

E = inspect.Parameter.empty
POS = "POSITIONAL_OR_KEYWORD"
KW = "KEYWORD_ONLY"


def _sig(fn) -> list[tuple[str, str, object, object]]:
    return [(p.name, p.kind.name, p.default, p.annotation) for p in inspect.signature(fn).parameters.values()]


def _ret(fn) -> object:
    return inspect.signature(fn).return_annotation


ALL_IDS = {
    "SPAN-MISSING", "SPAN-NOT-FOUND", "SPAN-MISMATCH", "SPAN-OFFSET", "SPAN-ADJ-LINE", "CODE-CARC", "CODE-RARC",
    "CODE-GROUP", "CODE-PAYER", "R-ORDER", "R-SWAP", "R-CONTRACTUAL", "R-BALANCE", "R-TOTALS", "R-COVERAGE",
    "R-DENIED-CARC", "EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA",
}
ROUTING_IDS = {"EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA"}


def test_package_imports():
    import remitwatch.verifier as v

    assert v.VerifierResult is not None and v.Finding is not None


def test_version_and_rule_ids():
    from remitwatch.verifier import models

    assert models.VERIFIER_VERSION == "2026-12-17.1"
    assert set(typing.get_args(models.RuleId)) == ALL_IDS and len(typing.get_args(models.RuleId)) == 19
    assert isinstance(models.RULE_IDS, frozenset) and models.RULE_IDS == ALL_IDS


def test_model_fields_and_order():
    from remitwatch.verifier import models

    assert list(models.Finding.model_fields) == ["field", "rule_id", "expected", "found", "source_span"]
    assert list(models.VerifierResult.model_fields) == ["claim_id", "source_sha256", "verifier_version", "status",
                                                        "findings"]
    assert typing.get_args(models.VerifierResult.model_fields["status"].annotation) == ("pass", "review")
    assert list(models.CoverageWindow.model_fields) == ["payer_id", "start", "end"]
    assert list(models.ClaimContext.model_fields) == ["claim_id", "date_of_service", "coverages"]
    for m in (models.Finding, models.VerifierResult, models.CoverageWindow, models.ClaimContext):
        assert m.model_config.get("extra") == "forbid", m
    assert dataclasses.is_dataclass(models.RuleInput) and models.RuleInput.__dataclass_params__.frozen
    assert [(f.name, f.type) for f in dataclasses.fields(models.RuleInput)] == [
        ("claim_id", "str"), ("page", "str"), ("reply", "ReplyClaim | None"),
        ("remittance", "ExtractedRemittance | None"), ("assembly_problems", "tuple[str, ...]"),
        ("remit_date", "date | None"), ("payer_id", "str | None"), ("context", "ClaimContext | None"),
        ("ref", "ReferenceData")]


def test_finding_span_is_the_extraction_span():
    from remitwatch.extraction import Span
    from remitwatch.verifier import models

    assert models.Finding.model_fields["source_span"].annotation == Span | None


def _finding(field="lines.1.paid_amount", rule_id="R-ORDER", found="9.00"):
    from remitwatch.verifier.models import Finding

    return Finding(field=field, rule_id=rule_id, expected=None, found=found, source_span=None)


def _result(status, findings):
    from remitwatch.verifier.models import VERIFIER_VERSION, VerifierResult

    return VerifierResult(claim_id="CLM-0001", source_sha256="0" * 64, verifier_version=VERIFIER_VERSION,
                          status=status, findings=findings)


def test_verifier_result_invariants():
    # Model contract bodies (section 2 validator), not stubs.
    a, b = _finding("claim.total_paid", "R-TOTALS"), _finding("lines.1.paid_amount", "R-ORDER")
    assert _result("pass", []).findings == []
    assert _result("review", [a, b]).status == "review"
    for status, findings in [("pass", [a]), ("review", []), ("review", [b, a]), ("review", [a, a])]:
        with pytest.raises(ValidationError):
            _result(status, findings)
    with pytest.raises(ValidationError):
        _finding(rule_id="R-NOPE")
    from remitwatch.verifier.models import ClaimContext, CoverageWindow

    ClaimContext(claim_id="CLM-0027", date_of_service=date(2025, 8, 14),
                 coverages=[CoverageWindow(payer_id="P1", start=date(2025, 1, 1), end=None)])
    with pytest.raises(ValidationError):
        CoverageWindow(payer_id="P1", start=date(2025, 1, 1), end=None, member_id="M1")


def test_registry_keys_and_targets():
    from remitwatch.verifier import codes, cross_field, models, spans, totals
    from remitwatch.verifier.registry import REGISTRY

    assert set(REGISTRY) == models.RULE_IDS - ROUTING_IDS
    assert {k: f"{fn.__module__}.{fn.__name__}" for k, fn in REGISTRY.items()} == {
        "SPAN-MISSING": "remitwatch.verifier.spans.span_missing",
        "SPAN-NOT-FOUND": "remitwatch.verifier.spans.span_not_found",
        "SPAN-MISMATCH": "remitwatch.verifier.spans.span_mismatch",
        "SPAN-OFFSET": "remitwatch.verifier.spans.span_offset",
        "SPAN-ADJ-LINE": "remitwatch.verifier.spans.span_adj_line",
        "CODE-CARC": "remitwatch.verifier.codes.code_carc",
        "CODE-RARC": "remitwatch.verifier.codes.code_rarc",
        "CODE-GROUP": "remitwatch.verifier.codes.code_group",
        "CODE-PAYER": "remitwatch.verifier.codes.code_payer",
        "R-ORDER": "remitwatch.verifier.cross_field.r_order",
        "R-SWAP": "remitwatch.verifier.cross_field.r_swap",
        "R-CONTRACTUAL": "remitwatch.verifier.cross_field.r_contractual",
        "R-BALANCE": "remitwatch.verifier.cross_field.r_balance",
        "R-COVERAGE": "remitwatch.verifier.cross_field.r_coverage",
        "R-DENIED-CARC": "remitwatch.verifier.cross_field.r_denied_carc",
        "R-TOTALS": "remitwatch.verifier.totals.r_totals",
    }
    assert len({id(fn) for fn in REGISTRY.values()}) == len(REGISTRY)
    for mod in (spans, codes, cross_field, totals):
        for name, fn in inspect.getmembers(mod, inspect.isfunction):
            if fn.__module__ == mod.__name__ and not name.startswith("_"):
                assert _sig(fn) == [("inp", POS, E, "RuleInput")], name
                assert _ret(fn) == "list[Finding]", name
    with pytest.raises(TypeError):
        REGISTRY["R-ORDER"] = None  # read-only mapping


def test_core_verify_signature():
    from remitwatch.verifier import core

    assert _sig(core.verify) == [
        ("extraction", POS, E, "ExtractionResult"), ("claim_id", KW, E, "str"), ("page", KW, E, "str"),
        ("ref", KW, E, "ReferenceData"), ("context", KW, E, "ClaimContext | None"),
        ("rules", KW, None, "Mapping[str, Rule] | None")]
    assert _ret(core.verify) == "VerifierResult"


def test_context_loader_signature():
    from remitwatch.verifier import context

    assert _sig(context.load_claim_contexts) == [("golden_dir", POS, E, "Path")]
    assert _ret(context.load_claim_contexts) == "dict[str, ClaimContext]"


def test_review_queue_signatures():
    from remitwatch.verifier import review_queue

    assert _sig(review_queue.ReviewQueue.__init__) == [("self", POS, E, E), ("path", POS, E, "Path")]
    assert _ret(review_queue.ReviewQueue.__init__) == "None"
    assert _sig(review_queue.ReviewQueue.add) == [("self", POS, E, E), ("result", POS, E, "VerifierResult")]
    assert _ret(review_queue.ReviewQueue.add) == "bool"
    assert _sig(review_queue.idempotency_key) == [("result", POS, E, "VerifierResult")]
    assert _ret(review_queue.idempotency_key) == "str"


def test_trace_signatures():
    from remitwatch.verifier import trace

    assert trace.SPAN_ATTRS == frozenset({"claim_id", "stage", "status", "source_sha256", "instructions_version",
                                          "verifier_version", "findings_count", "rule_ids", "rules_run"})
    assert isinstance(trace.SPAN_ATTRS, frozenset)
    assert _sig(trace.traced_verify) == [
        ("extraction", POS, E, "ExtractionResult"), ("claim_id", KW, E, "str"), ("page", KW, E, "str"),
        ("ref", KW, E, "ReferenceData"), ("context", KW, E, "ClaimContext | None")]
    assert _ret(trace.traced_verify) == "VerifierResult"
    assert _sig(trace.span_attributes) == [
        ("result", POS, E, "VerifierResult"), ("rules_run", KW, E, "int"), ("instructions_version", KW, E, "str")]
    assert _ret(trace.span_attributes) == "dict[str, str | int]"


def test_routing_signature():
    from remitwatch.verifier import routing

    assert _sig(routing.route_case) == [
        ("claim_id", POS, E, "str"), ("extraction", POS, E, "ExtractionResult"), ("page", POS, E, "str"),
        ("ref", POS, E, "ReferenceData"), ("context", POS, E, "ClaimContext | None"),
        ("queue", POS, E, "ReviewQueue")]
    assert _ret(routing.route_case) == "tuple[VerifierResult, ExtractedRemittance | None]"


def test_reference_group_code_signature():
    from remitwatch.reference import GroupCodeInfo, ReferenceData

    assert _sig(ReferenceData.group_code) == [
        ("self", POS, E, E), ("code", POS, E, "str"), ("on", KW, E, "date")]
    assert _ret(ReferenceData.group_code) == "GroupCodeInfo"
    assert isinstance(ReferenceData.group_codes_version, property)
    assert _ret(ReferenceData.group_codes_version.fget) == "str"
    assert list(GroupCodeInfo.model_fields) == ["code", "label", "valid_from", "valid_to"]
    # versions keeps exactly three keys (MatchResult.table_versions feeds recorded explain requests).
    from remitwatch.reference import load_reference_data

    assert set(load_reference_data().versions) == {"carc", "rarc", "payers"}


def test_claim_result_fields():
    from remitwatch.extractor.service import ClaimResult

    assert list(ClaimResult.model_fields) == ["reported_claim_id", "result", "totals_checked", "reply"]
    assert ClaimResult.model_fields["totals_checked"].default is False
    assert ClaimResult.model_fields["reply"].default is None


def test_assembly_result_rename():
    import remitwatch.extraction as extraction

    assert list(extraction.AssemblyResult.model_fields) == ["remittance", "header_problems"]
    assert not hasattr(extraction, "VerificationResult")


def test_verifier_eval_entry_point():
    # Arguments are open (PLAN section 5: run_verifier_eval(...)); B fixes them on verifier/eval.
    from remitwatch.evalrun import verifier_eval

    assert _ret(verifier_eval.run_verifier_eval) == "VerifierEvalScores"
    from pydantic import BaseModel

    assert issubclass(verifier_eval.VerifierEvalScores, BaseModel)
