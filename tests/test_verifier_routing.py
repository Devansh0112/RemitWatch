"""Biller review queue (idempotency, redaction) and route_case (review skips the agent; pass hands on the remittance).

route_case calls trace.traced_verify (verifier/grounding owns the span). Here it is replaced by a spy around
core.verify with the R-* rules, so these tests do not depend on another package's stubs.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

from remitwatch.extractor.reply import ModelReply
from remitwatch.extractor.service import AuditRecord, ExtractionResult, extract
from remitwatch.extraction import Span
from remitwatch.reference import load_reference_data
from remitwatch.verifier import core, cross_field, routing, totals, trace
from remitwatch.verifier.context import load_claim_contexts
from remitwatch.verifier.models import VERIFIER_VERSION, Finding, VerifierResult
from remitwatch.verifier.review_queue import ReviewQueue, idempotency_key
from tests.oracle_fixtures import oracle, page

ROOT = Path(__file__).resolve().parent.parent
REF = load_reference_data()
CTX = load_claim_contexts(ROOT / "data" / "golden")
MINE = {"R-ORDER": cross_field.r_order, "R-SWAP": cross_field.r_swap, "R-CONTRACTUAL": cross_field.r_contractual,
        "R-BALANCE": cross_field.r_balance, "R-COVERAGE": cross_field.r_coverage,
        "R-DENIED-CARC": cross_field.r_denied_carc, "R-TOTALS": totals.r_totals}
NAME = "SYN-Emerson Larsen"  # synthetic canary, printed on the CLM-0008 page


def _finding(rule_id="R-BALANCE", field="lines.1.paid_amount", found="101.01", expected="101.00", span=None):
    return Finding(field=field, rule_id=rule_id, expected=expected, found=found, source_span=span)


def _review(*findings, claim_id="CLM-0008", sha="a" * 64) -> VerifierResult:
    fs = list(findings) or [_finding()]
    return core._result(claim_id, sha, fs)


# ---------- idempotency key ----------

def test_idempotency_key_formula():
    result = _review(_finding("R-SWAP", "lines.1.allowed_amount"), _finding("R-BALANCE"), _finding("R-BALANCE", "x"))
    raw = f"CLM-0008|{'a' * 64}|{VERIFIER_VERSION}|R-BALANCE,R-SWAP"
    assert idempotency_key(result) == hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_idempotency_key_changes_with_each_part():
    base = idempotency_key(_review())
    assert idempotency_key(_review(claim_id="CLM-0009")) != base
    assert idempotency_key(_review(sha="b" * 64)) != base
    assert idempotency_key(_review(_finding("R-ORDER"))) != base
    other = _review().model_copy(update={"verifier_version": "x"})
    assert idempotency_key(other) != base


# ---------- queue ----------

def test_same_result_twice_stores_one_entry(tmp_path):
    q = ReviewQueue(tmp_path / "out" / "review_queue.jsonl")
    assert q.add(_review()) is True
    assert q.add(_review()) is False
    lines = q.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["idempotency_key"] == idempotency_key(_review())
    assert entry["claim_id"] == "CLM-0008" and entry["rule_ids"] == ["R-BALANCE"]
    assert entry["findings"] == [{"field": "lines.1.paid_amount", "rule_id": "R-BALANCE", "expected": "101.00",
                                  "found": "101.01", "source_span": None}]


def test_queue_reloads_its_file_so_a_rerun_adds_nothing(tmp_path):
    path = tmp_path / "review_queue.jsonl"
    ReviewQueue(path).add(_review())
    again = ReviewQueue(path)
    assert again.add(_review()) is False
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1
    assert len(again) == 1


def test_pass_result_is_refused(tmp_path):
    q = ReviewQueue(tmp_path / "q.jsonl")
    with pytest.raises(ValueError):
        q.add(core._result("CLM-0008", "a" * 64, []))
    assert not q.path.exists()


def test_found_expected_and_span_text_are_redacted(tmp_path):
    src = page("CLM-0008")
    start = src.index(NAME)
    span = Span(start=start, end=start + len(NAME), text=NAME)
    result = _review(_finding("SPAN-NOT-FOUND", "payer_id", found=NAME, expected=f"Patient: {NAME}", span=span),
                     _finding("SCHEMA", "remit_date", found=f"quote '{NAME}' not found on L07", expected=None))
    q = ReviewQueue(tmp_path / "q.jsonl")
    q.add(result)
    text = q.path.read_text(encoding="utf-8")
    assert NAME not in text and "Larsen" not in text
    entry = json.loads(text)
    by_rule = {f["rule_id"]: f for f in entry["findings"]}
    assert by_rule["SPAN-NOT-FOUND"]["found"] == "[NAME]"
    assert by_rule["SPAN-NOT-FOUND"]["expected"] == "Patient: [NAME]"
    assert by_rule["SPAN-NOT-FOUND"]["source_span"] == {"kind": "span", "start": start, "end": start + len(NAME),
                                                        "text": "[NAME]"}
    assert by_rule["SCHEMA"]["found"] == "quote '[NAME]' not found on L07"


def test_finding_field_is_redacted(tmp_path):  # B->C BLOCKING 1: a SCHEMA field comes from problem text
    q = ReviewQueue(tmp_path / "q.jsonl")
    q.add(_review(_finding("SCHEMA", f"lines.1.{NAME}", found="bad", expected=None)))
    text = q.path.read_text(encoding="utf-8")
    assert NAME not in text and "Larsen" not in text
    (f,) = json.loads(text)["findings"]
    assert f["field"] == "lines.1.[NAME]"


# ---------- route_case ----------

class _Fixed:
    def __init__(self, raw):
        self.raw = raw

    def read(self, labeled_page):
        return self.raw, "fixed"


def _extract(claim) -> ExtractionResult:
    cid = claim.claim_id.value
    return extract(page(cid), _Fixed(ModelReply(claims=[claim]).model_dump_json()), REF)


@pytest.fixture
def spy(monkeypatch):
    calls = []

    def fake(extraction, *, claim_id, page, ref, context):
        calls.append({"claim_id": claim_id, "page": page, "ref": ref, "context": context})
        return core.verify(extraction, claim_id=claim_id, page=page, ref=ref, context=context, rules=MINE)

    monkeypatch.setattr(trace, "traced_verify", fake)
    return calls


def test_pass_returns_the_remittance_and_queues_nothing(tmp_path, spy):
    ex = _extract(oracle("CLM-0008"))
    q = ReviewQueue(tmp_path / "review_queue.jsonl")
    verdict, remittance = routing.route_case("CLM-0008", ex, page("CLM-0008"), REF, CTX["CLM-0008"], q)
    assert verdict.status == "pass"
    assert remittance == ex.claims[0].result.remittance and remittance is not None
    assert len(q) == 0 and not q.path.exists()
    assert spy == [{"claim_id": "CLM-0008", "page": page("CLM-0008"), "ref": REF, "context": CTX["CLM-0008"]}]


def test_review_returns_no_remittance_and_goes_to_the_queue(tmp_path, spy):
    claim = oracle("CLM-0008")
    claim.lines[0].paid_amount.value = "101.01"  # a #2 defect: grounding may hold, R-BALANCE fires
    ex = _extract(claim)
    q = ReviewQueue(tmp_path / "review_queue.jsonl")
    verdict, remittance = routing.route_case("CLM-0008", ex, page("CLM-0008"), REF, CTX["CLM-0008"], q)
    assert verdict.status == "review" and remittance is None
    assert "R-BALANCE" in {f.rule_id for f in verdict.findings}
    assert len(q) == 1
    routing.route_case("CLM-0008", ex, page("CLM-0008"), REF, CTX["CLM-0008"], q)  # retried case: still one entry
    assert len(q.path.read_text(encoding="utf-8").splitlines()) == 1


def test_extraction_failure_goes_to_review(tmp_path, spy):
    ex = ExtractionResult(claims=[], audit=AuditRecord(source_sha256="c" * 64, model=None, instructions_version="x",
                                                       raw_reply=None, table_versions={}, failure="reply holds no claims"))
    q = ReviewQueue(tmp_path / "q.jsonl")
    verdict, remittance = routing.route_case("CLM-0001", ex, page("CLM-0001"), REF, None, q)
    assert remittance is None and [f.rule_id for f in verdict.findings] == ["EXTRACT-FAILED"]
    assert len(q) == 1


def test_routing_never_reaches_match_explain_or_a_model():
    tree = ast.parse((ROOT / "remitwatch" / "verifier" / "routing.py").read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module]
    banned = ("remitwatch.matcher", "remitwatch.agent", "remitwatch.llm", "anthropic")
    assert not [m for m in names if m.startswith(banned)], names
