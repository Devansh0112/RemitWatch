"""core.verify: routing ids (EXTRACT-FAILED, DUP-CLAIM, SCHEMA), invariants, SCHEMA dedupe, determinism.

The golden proof runs the rules this package owns (R-*). SPAN-*/CODE-* belong to verifier/grounding; the
integration branch runs the full REGISTRY over the 50 (Ben's eval, GV1).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from remitwatch.extractor.reply import ModelReply
from remitwatch.extractor.service import AuditRecord, ClaimResult, ExtractionResult, extract
from remitwatch.extraction import AssemblyResult, LineInReview, Span
from remitwatch.reference import load_reference_data
from remitwatch.verifier import core
from remitwatch.verifier import cross_field, totals
from remitwatch.verifier.context import load_claim_contexts
from remitwatch.verifier.models import VERIFIER_VERSION, Finding, RuleInput, VerifierResult
from tests.oracle_fixtures import claim_ids, oracle, oracle_reply, page

ROOT = Path(__file__).resolve().parent.parent
REF = load_reference_data()
CTX = load_claim_contexts(ROOT / "data" / "golden")
MINE = {"R-ORDER": cross_field.r_order, "R-SWAP": cross_field.r_swap, "R-CONTRACTUAL": cross_field.r_contractual,
        "R-BALANCE": cross_field.r_balance, "R-COVERAGE": cross_field.r_coverage,
        "R-DENIED-CARC": cross_field.r_denied_carc, "R-TOTALS": totals.r_totals}


class _Fixed:
    def __init__(self, raw: str):
        self.raw = raw

    def read(self, labeled_page: str) -> tuple[str, str]:
        return self.raw, "fixed"


def _extract(cid: str, claims=None, src: str | None = None) -> ExtractionResult:
    reply = ModelReply(claims=claims if claims is not None else [oracle(cid)])
    return extract(page(cid) if src is None else src, _Fixed(reply.model_dump_json()), REF)


def _built(cid: str, claim) -> ExtractionResult:
    """What service.extract returns once consolidation lands: build_and_assemble only (no legacy checks.py)."""
    from remitwatch.extraction import source_hash
    from remitwatch.extractor.build import build_and_assemble

    src = page(cid)
    return ExtractionResult(
        claims=[ClaimResult(reported_claim_id=cid, result=build_and_assemble(claim, src, REF), reply=claim)],
        audit=AuditRecord(source_sha256=source_hash(src), model="fixed", instructions_version="x", raw_reply=None,
                          table_versions=REF.versions, failure=None))


def _verify(cid: str, extraction: ExtractionResult, rules=MINE, context="golden", src=None) -> VerifierResult:
    return core.verify(extraction, claim_id=cid, page=page(cid) if src is None else src, ref=REF,
                       context=CTX.get(cid) if context == "golden" else context, rules=rules)


def _ids(result: VerifierResult) -> set[str]:
    return {f.rule_id for f in result.findings}


# ---------- golden: 0 findings on all 50 (oracle and fixture replies) ----------

def test_golden_oracle_50_pass_with_zero_findings():
    for cid in claim_ids():
        result = _verify(cid, _extract(cid))
        assert result.status == "pass" and result.findings == [], (cid, result.findings)
        assert result.claim_id == cid and result.verifier_version == VERIFIER_VERSION


def _saved_replies(run_dir: Path) -> dict[str, str]:
    out = {}
    for path in sorted(run_dir.glob("CLM-*.json")):
        out[path.stem] = ExtractionResult.model_validate_json(path.read_text(encoding="utf-8")).audit.raw_reply
    return out


def test_golden_fixture_50_pass_with_zero_findings():
    replies = _saved_replies(ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5")
    assert len(replies) == 50
    for cid, raw in replies.items():
        result = _verify(cid, extract(page(cid), _Fixed(raw), REF))
        assert result.status == "pass" and result.findings == [], (cid, result.findings)


def test_golden_live_recording_50_pass_with_zero_findings():
    (calls,) = sorted((ROOT / "evals" / "recordings").glob("*/calls.jsonl"))
    rows = [json.loads(l) for l in calls.read_text(encoding="utf-8").splitlines() if l.strip()]
    replies = {r["case_id"]: r["response"]["content"][0]["text"] for r in rows if r["purpose"] == "extract"}
    assert len(replies) == 50
    for cid, raw in sorted(replies.items()):
        result = _verify(cid, extract(page(cid), _Fixed(raw), REF))
        assert result.findings == [], (cid, result.findings)


# ---------- routing ids ----------

def _audit(failure=None, sha="0" * 64) -> AuditRecord:
    return AuditRecord(source_sha256=sha, model=None, instructions_version="x", raw_reply=None, table_versions={},
                       failure=failure)


@pytest.mark.parametrize("failure, category", [
    ("reader failed: RuntimeError: boom SYN-Avery Silva", "reader failed"),
    ("reply has the wrong shape: 3 errors", "reply has the wrong shape"),
    ("reply holds no claims", "reply holds no claims"),
])
def test_extraction_failure_is_extract_failed_with_category_only(failure, category):
    result = _verify("CLM-0001", ExtractionResult(claims=[], audit=_audit(failure)))
    assert result.status == "review"
    assert [(f.field, f.rule_id, f.found, f.expected, f.source_span) for f in result.findings] == [
        ("*", "EXTRACT-FAILED", category, None, None)]
    assert result.source_sha256 == "0" * 64


def test_claim_not_reported_is_extract_failed():
    result = _verify("CLM-0002", _extract("CLM-0001"))
    assert [(f.field, f.rule_id, f.found) for f in result.findings] == [("*", "EXTRACT-FAILED", "claim not reported")]


def test_claim_without_reply_is_extract_failed():  # C->A NIT 8: legacy saved runs have reply=None
    extraction = _built("CLM-0008", oracle("CLM-0008"))
    extraction.claims[0].reply = None
    result = _verify("CLM-0008", extraction)
    assert result.status == "review"
    assert [(f.field, f.rule_id, f.found, f.expected, f.source_span) for f in result.findings] == [
        ("*", "EXTRACT-FAILED", "no reply", None, None)]


def test_claim_reported_twice_goes_to_review():  # moved from test_service.py
    claim = oracle("CLM-0007")
    extraction = _extract("CLM-0007", claims=[claim, claim.model_copy(deep=True)])
    assert len(extraction.claims) == 2
    result = _verify("CLM-0007", extraction)
    assert [(f.field, f.rule_id, f.found, f.source_span) for f in result.findings] == [
        ("claim_id", "DUP-CLAIM", "CLM-0007", None)]


def test_totals_failure_sends_whole_claim_to_review():  # moved from test_service.py
    reply = oracle_reply("CLM-0008")
    reply.claims[0].lines = reply.claims[0].lines[:1]
    result = _verify("CLM-0008", _extract("CLM-0008", claims=reply.claims))
    assert result.status == "review"
    assert ("claim.total_billed", "R-TOTALS", "220.00", "288.00") in [
        (f.field, f.rule_id, f.expected, f.found) for f in result.findings]


# ---------- SCHEMA mapping and dedupe ----------

def _with_problems(header=(), review=()) -> ExtractionResult:
    good = _extract("CLM-0008")
    remit = good.claims[0].result.remittance
    if review:
        remit = remit.model_copy(update={"lines": remit.lines[1:], "lines_in_review": [
            LineInReview(line_number=n, problems=list(p)) for n, p in review]})
    result = AssemblyResult(remittance=None if header else remit, header_problems=list(header))
    claim = good.claims[0].model_copy(update={"result": result})
    return good.model_copy(update={"claims": [claim]})


def test_assembly_problems_become_schema_findings():
    ex = _with_problems(header=["remit_date.value: Input should be a valid date", "payer_id: Field required"])
    result = _verify("CLM-0008", ex, rules={})
    assert [(f.field, f.rule_id, f.found, f.expected, f.source_span) for f in result.findings] == [
        ("payer_id", "SCHEMA", "Field required", None, None),
        ("remit_date", "SCHEMA", "Input should be a valid date", None, None)]


def test_line_in_review_problems_use_line_number_paths():
    ex = _with_problems(review=[(1, ["paid_amount.proof: Field required",
                                     "adjustments.0.carc.value: String should match pattern"])])
    result = _verify("CLM-0008", ex, rules={})
    assert [(f.field, f.found) for f in result.findings] == [
        ("lines.1.adjustments.0.carc", "String should match pattern"), ("lines.1.paid_amount", "Field required")]


def test_rule_input_is_built_from_the_reply():
    seen: list[RuleInput] = []
    ex = _with_problems(review=[(1, ["paid_amount.proof: Field required"])])
    _verify("CLM-0008", ex, rules={"R-ORDER": lambda inp: seen.append(inp) or []})
    (inp,) = seen
    assert inp.claim_id == "CLM-0008" and inp.page == page("CLM-0008")
    assert inp.reply == oracle("CLM-0008") and inp.remittance is not None
    assert inp.remit_date == date(2025, 8, 14) and inp.payer_id == "PAYER-BLUEPEAK"
    assert inp.context == CTX["CLM-0008"] and inp.ref is REF
    assert inp.assembly_problems == ("lines.1.paid_amount.proof: Field required",)


def test_rule_input_unparseable_date_and_unknown_payer_are_none():
    claim = oracle("CLM-0008")
    claim.remit_date.value = "14-Aug-2025"
    claim.payer_name.value = "Nobody Health"
    seen: list[RuleInput] = []
    _verify("CLM-0008", _extract("CLM-0008", claims=[claim]), rules={"R-ORDER": lambda i: seen.append(i) or []})
    assert seen[0].remit_date is None and seen[0].payer_id is None


def _fake(rule_id, field, found="x", span=None):
    return lambda inp: [Finding(field=field, rule_id=rule_id, expected=None, found=found, source_span=span)]


@pytest.mark.parametrize("covering", ["lines.1.paid_amount", "lines.1", "lines.1.paid_amount.proof"])
def test_schema_dropped_when_span_or_code_covers_the_field(covering):
    ex = _with_problems(review=[(1, ["paid_amount.proof: Field required"])])
    for rule_id in ("SPAN-NOT-FOUND", "CODE-CARC"):
        result = _verify("CLM-0008", ex, rules={rule_id: _fake(rule_id, covering)})
        assert _ids(result) == {rule_id}, (rule_id, covering)


def test_schema_kept_when_only_a_sibling_or_cross_field_rule_fires():
    ex = _with_problems(review=[(1, ["paid_amount.proof: Field required"])])
    for rule_id, field in (("SPAN-NOT-FOUND", "lines.1.paid"), ("SPAN-NOT-FOUND", "lines.10.paid_amount"),
                           ("R-BALANCE", "lines.1.paid_amount")):
        result = _verify("CLM-0008", ex, rules={rule_id: _fake(rule_id, field)})
        assert _ids(result) == {rule_id, "SCHEMA"}, (rule_id, field)


def test_missing_remittance_without_problems_is_still_review():
    good = _extract("CLM-0008")
    claim = good.claims[0].model_copy(update={"result": AssemblyResult(remittance=None)})
    result = _verify("CLM-0008", good.model_copy(update={"claims": [claim]}), rules={})
    assert [(f.field, f.rule_id) for f in result.findings] == [("remittance", "SCHEMA")]


# ---------- invariants ----------

def test_every_rule_runs_no_early_exit_and_findings_are_sorted_and_deduped():
    rules = {"R-SWAP": lambda inp: [Finding(field="lines.2.x", rule_id="R-SWAP", expected=None, found="b",
                                            source_span=None)] * 2,
             "R-ORDER": _fake("R-ORDER", "lines.1.x", "a"),
             "R-BALANCE": _fake("R-BALANCE", "lines.1.x", None)}
    result = _verify("CLM-0008", _extract("CLM-0008"), rules=rules)
    assert [(f.field, f.rule_id, f.found) for f in result.findings] == [
        ("lines.1.x", "R-BALANCE", None), ("lines.1.x", "R-ORDER", "a"), ("lines.2.x", "R-SWAP", "b")]


def test_same_input_twice_is_byte_identical():
    claim = oracle("CLM-0007")
    for line in claim.lines:
        line.paid_amount = line.billed_amount.model_copy(deep=True)
    ex = _extract("CLM-0007", claims=[claim])
    a, b = _verify("CLM-0007", ex), _verify("CLM-0007", ex)
    assert a.status == "review" and a.model_dump_json() == b.model_dump_json()


def test_default_registry_is_used_when_rules_is_none(monkeypatch):
    from remitwatch.verifier import registry

    monkeypatch.setattr(core, "REGISTRY", {"R-ORDER": _fake("R-ORDER", "lines.1.paid_amount")})
    result = core.verify(_extract("CLM-0008"), claim_id="CLM-0008", page=page("CLM-0008"), ref=REF,
                         context=CTX["CLM-0008"])
    assert _ids(result) == {"R-ORDER"}
    assert core.REGISTRY is not registry.REGISTRY  # patched copy, the real one is untouched


@pytest.mark.parametrize("field", ["billed_amount", "allowed_amount", "paid_amount", "adjustments.0.amount"])
def test_unparseable_value_skipped_by_rules_is_reported_by_schema_or_span_mismatch(field):
    claim = oracle("CLM-0008")
    line = claim.lines[0]
    target = line.adjustments[0].amount if field.startswith("adjustments") else getattr(line, field)
    target.value = "abc"
    result = _verify("CLM-0008", _built("CLM-0008", claim))
    assert any(f.rule_id in {"SCHEMA", "SPAN-MISMATCH"} and f.field == f"lines.1.{field}"
               for f in result.findings), result.findings
    assert result.status == "review"


def test_source_span_table_per_rule():
    # V6-AC2: span present for R-ORDER/R-SWAP/R-CONTRACTUAL/R-BALANCE when the value is on the page; null for
    # R-COVERAGE, R-TOTALS, R-DENIED-CARC, EXTRACT-FAILED, DUP-CLAIM and SCHEMA.
    claim = oracle("CLM-0008")
    claim.lines[0].billed_amount, claim.lines[0].allowed_amount = (claim.lines[0].allowed_amount,
                                                                   claim.lines[0].billed_amount)
    claim.lines[1].adjustments = []  # paid 0.00, billed 68.00: R-DENIED-CARC and R-BALANCE
    result = _verify("CLM-0008", _extract("CLM-0008", claims=[claim]), context=None)
    by_rule = {}
    for f in result.findings:
        by_rule.setdefault(f.rule_id, []).append(f.source_span)
    for rule_id in ("R-SWAP", "R-CONTRACTUAL", "R-BALANCE"):
        assert all(isinstance(s, Span) for s in by_rule[rule_id]), rule_id
    for rule_id in ("R-COVERAGE", "R-TOTALS", "R-DENIED-CARC"):
        assert by_rule[rule_id] and all(s is None for s in by_rule[rule_id]), rule_id
