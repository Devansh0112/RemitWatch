"""Verifier eval set (BACKLOG V7, PLAN section 2 "Eval case format"). No LLM, no network.

Tests marked `integration` need the real verifier (A + C); on a branch where core.verify is still a stub they
skip, and they run on verifier-integration. Everything else runs against fakes.
"""

from __future__ import annotations

import ast
import json
from collections import Counter
from datetime import date
from pathlib import Path
from types import MappingProxyType

import pytest

from remitwatch.evalrun import verifier_eval as ve
from remitwatch.extraction import Span, source_hash
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.values import agrees
from remitwatch.reference import load_reference_data
from remitwatch.verifier.models import RULE_IDS, VERIFIER_VERSION, ClaimContext, CoverageWindow, Finding, VerifierResult

ROOT = Path(__file__).resolve().parent.parent
REF = load_reference_data()
CASES = ve.load_cases()
BY_ID = {c.id: c for c in CASES}
GROUNDING_IDS = {"SPAN-MISSING", "SPAN-NOT-FOUND", "SPAN-MISMATCH", "SPAN-OFFSET", "SPAN-ADJ-LINE"}


def golden_contexts() -> dict[str, ClaimContext]:
    """Test-only stand-in for verifier.context.load_claim_contexts (Chloe's): claim dos + patient coverages."""
    claims = json.loads((ROOT / "data/golden/claims.json").read_text())
    patients = {p["patient_ref"]: p for p in json.loads((ROOT / "data/golden/patients.json").read_text())}
    return {c["claim_id"]: ClaimContext(
        claim_id=c["claim_id"], date_of_service=date.fromisoformat(c["date_of_service"]),
        coverages=[CoverageWindow(payer_id=w["payer_id"], start=date.fromisoformat(w["start"]),
                                  end=None if w["end"] is None else date.fromisoformat(w["end"]))
                   for w in patients[c["patient_ref"]]["coverages"]]) for c in claims}


def _verdict(claim_id: str, page: str, ids: list[str], fields: list[str] | None = None) -> VerifierResult:
    findings = sorted({Finding(field=f, rule_id=i, expected=None, found=None, source_span=None).model_dump_json()
                       for i in ids for f in (fields or ["*"])})
    return VerifierResult(claim_id=claim_id, source_sha256=source_hash(page), verifier_version=VERIFIER_VERSION,
                          status="review" if ids else "pass",
                          findings=[Finding.model_validate_json(f) for f in findings])


def _verifier_built() -> bool:
    try:
        ve.run_case(BY_ID["T10"], REF, golden_contexts(), verify=_core_verify())
    except ve.NOT_BUILT:
        return False
    return True


def _core_verify():
    from remitwatch.verifier.core import verify
    return verify


integration = pytest.mark.skipif(not _verifier_built(), reason="needs the real verifier (verifier-integration)")


# ---------- the case file ----------

def test_case_counts_meet_the_minimum():
    counts = Counter(c.failure_mode for c in CASES)
    assert counts["1"] >= 10 and counts["2"] >= 9 and counts["trap"] >= 8  # V7-AC4 list: H1-H10, W1-W9, T1-T8
    assert len(CASES) >= 27


def test_case_ids_and_shape():
    raw = json.loads(ve.VERIFIER_CASES.read_text())
    assert [c["id"] for c in raw] == [c.id for c in CASES]
    for c in raw:
        assert set(c) <= {"id", "failure_mode", "base_claim", "mutation", "expected_status", "expected_rule_ids",
                          "allowed_extra_rule_ids", "expected_fields", "description"}
        assert c["base_claim"].startswith("CLM-") and (ROOT / "data/eobs" / f"{c['base_claim']}.txt").exists()
    for c in CASES:
        assert set(c.expected_rule_ids) <= RULE_IDS and not set(c.expected_rule_ids) & set(c.allowed_extra_rule_ids)
        # routing ids never come from a single mutation
        assert not {"EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA"} & set(c.expected_rule_ids + c.allowed_extra_rule_ids)


def test_minimum_list_is_covered():
    # V7-AC4 names one defect per expected rule; together they cover every non-routing rule id
    covered = {r for c in CASES for r in c.expected_rule_ids}
    assert covered == RULE_IDS - {"EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA"}
    assert {c.id for c in CASES} >= {f"H{i}" for i in range(1, 11)} | {f"W{i}" for i in range(1, 10)} | \
        {f"T{i}" for i in range(1, 9)}


def test_no_mode2_case_allows_both_swap_and_order():
    for c in CASES:
        if c.failure_mode == "2":
            assert not {"R-SWAP", "R-ORDER"} <= set(c.expected_rule_ids + c.allowed_extra_rule_ids), c.id


def test_bad_cases_are_rejected():
    good = json.loads(ve.VERIFIER_CASES.read_text())[0]
    for bad in ({**good, "expected_rule_ids": ["R-NOPE"]}, {**good, "failure_mode": "trap"},
                {**good, "expected_status": "pass"}, {**good, "expected_rule_ids": []},
                {**good, "mutation": {"op": "rewrite_everything"}}, {**good, "extra": 1}):
        with pytest.raises(ValueError):
            ve.EvalCase.model_validate(bad)


@pytest.mark.parametrize("mutation", [
    {"op": "set_quoted", "path": "lines.1.paid_amount", "ocurrence": 99},   # typo: used to build golden unchanged
    {"op": "set_value", "path": "lines.1.paid_amount", "value": "1.00", "text": "1.00"},
    {"op": "set_value", "path": "lines.1.paid_amount"},                      # required key missing
    {"op": "swap", "a": "lines.1.paid_amount"},
    {"op": "shift_span", "path": "lines.1.paid_amount", "k": 1, "by": 2},
    {"op": "set_context", "coverage_ends": "2025-01-01"},
    {"op": "edit_page", "edits": [{"path": "lines.1.paid_amount", "txt": "1.00"}]},
    {"op": "drop", "path": "lines.1.paid_amount", "at": 0},
])
def test_unknown_or_missing_mutation_keys_are_rejected(mutation):
    good = json.loads(ve.VERIFIER_CASES.read_text())[0]
    with pytest.raises(ValueError):
        ve.EvalCase.model_validate({**good, "mutation": mutation})


def test_a_mutation_that_changes_nothing_fails_the_build():
    good = json.loads(ve.VERIFIER_CASES.read_text())
    h = next(c for c in good if c["mutation"]["op"] == "set_quoted")
    golden_claim, _ = ve.golden(h["base_claim"])
    path = h["mutation"]["path"]
    noop = ve.EvalCase.model_validate({**h, "mutation": {"op": "set_quoted", "path": path,
                                                         "occurrence": ve.get_path(golden_claim, path)["quote"]["occurrence"]}})
    with pytest.raises(ValueError, match="changes nothing"):
        ve.build_case(noop)
    zero = ve.EvalCase.model_validate({**h, "mutation": {"op": "shift_span", "path": path, "k": 0}})
    with pytest.raises(ValueError, match="changes nothing"):
        ve.build_case(zero)


def test_set_context_to_the_same_date_fails():
    ctx = golden_contexts()["CLM-0034"]
    with pytest.raises(ValueError, match="changes nothing"):
        ve.case_context(ctx, {"date_of_service": ctx.date_of_service.isoformat()})


# ---------- the builder: one known defect, deterministic, synthetic ----------

def _leaves(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _leaves(v, f"{path}.{i}")
    else:
        yield path, node


def _reply_paths(claim: dict) -> dict[str, object]:
    """Flatten a reply claim to {path: leaf}, lines numbered from 1 like the case paths."""
    flat = {}
    for p, v in _leaves(claim):
        parts = p.split(".")
        if parts[0] == "lines":
            parts[1] = str(int(parts[1]) + 1)
        flat[".".join(parts)] = v
    return flat


def _declared(case) -> list[str]:
    m = case.mutation.model_dump()
    if m["op"] in ("swap",):
        return [m["a"], m["b"]]
    if m["op"] == "edit_page":
        return [e["path"] for e in m.get("edits") or [m]]
    return [m["path"]] if "path" in m else []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_each_case_changes_exactly_its_declared_thing(case):
    base, base_page = ve.golden(case.base_claim)
    built = ve.build_case(case)
    assert built == ve.build_case(case)  # deterministic
    mutated = built.reply["claims"][0]
    op = case.mutation.op
    changed = {p for p in set(_reply_paths(base)) | set(_reply_paths(mutated))
               if _reply_paths(base).get(p, "<absent>") != _reply_paths(mutated).get(p, "<absent>")}
    if op in ("shift_span", "set_context"):
        assert changed == set() and built.page == base_page
        if op == "set_context":
            base_ctx = golden_contexts()[case.base_claim]
            assert ve.case_context(base_ctx, built.context_update) != base_ctx, case.id
        else:
            assert built.shift["k"] != 0, case.id
        assert (built.shift is not None) == (op == "shift_span")
        assert (built.context_update is not None) == (op == "set_context")
        return
    assert built.shift is None and built.context_update is None
    if op in ("drop", "add_line"):
        assert changed, case.id  # list shape changed
        assert built.page == base_page
        if op == "drop":
            assert len(_reply_paths(mutated)) < len(_reply_paths(base))
        return
    assert changed or built.page != base_page, case.id  # at least one thing changed (V7-AC2)
    if op in ("set_value", "set_quoted", "swap"):
        assert changed, case.id
    declared = _declared(case)
    # every changed leaf sits under a declared path; occurrences may be recounted on an edited line only
    for p in changed:
        under = any(p == d or p.startswith(d + ".") for d in declared)
        assert under or (op == "edit_page" and p.endswith(".quote.occurrence")), (case.id, p)
    if op == "edit_page":
        assert built.page != base_page and len(built.page.splitlines()) == len(base_page.splitlines())
    else:
        assert built.page == base_page


def _grounded(claim: dict, page: str) -> list[str]:
    """Paths whose quote is not found (strict occurrence; totals value-only) or does not agree. Test helper only."""
    bad = []
    for path, qv in ve.quoted_values(claim):
        q = qv["quote"]
        occ = 1 if path in ("total_billed", "total_paid") else q["occurrence"]
        if find_quote(page, q["line"], q["text"], occ) is None or not agrees(ve.kind_of(path), qv["value"], q["text"]):
            bad.append(path)
    return bad


def test_golden_bases_are_grounded():
    for cid in sorted({c.base_claim for c in CASES}):
        claim, page = ve.golden(cid)
        assert _grounded(claim, page) == [], cid


@pytest.mark.parametrize("case", [c for c in CASES
                                  if not set(c.expected_rule_ids + c.allowed_extra_rule_ids) & GROUNDING_IDS],
                         ids=lambda c: c.id)
def test_meaning_cases_and_traps_stay_grounded(case):
    # #2 and traps (and the code-only #1 cases) keep every quote on the page: the defect is in the meaning
    built = ve.build_case(case)
    assert _grounded(built.reply["claims"][0], built.page) == [], case.id


def test_edit_page_recounts_occurrences():
    built = ve.build_case(BY_ID["T4"])  # allowed becomes a second "150.00" on the same line
    allowed = built.reply["claims"][0]["lines"][0]["allowed_amount"]
    assert allowed["value"] == "150.00" and allowed["quote"]["occurrence"] == 2
    assert find_quote(built.page, "L09", "150.00", 2) is not None


def test_edit_page_null_value():
    built = ve.build_case(BY_ID["T5"])
    assert built.reply["claims"][0]["lines"][0]["allowed_amount"] is None and "—" in built.page


def test_shift_span_moves_one_proof():
    from remitwatch.extractor.service import extract

    built = ve.build_case(BY_ID["H7"])
    extraction = extract(built.page, ve._StaticReader(json.dumps(built.reply)), REF)
    shifted = ve.shift_span(extraction, "CLM-0001", "lines.1.paid_amount", 1)
    before = extraction.claims[0].result.remittance
    after = shifted.claims[0].result.remittance
    assert after.lines[0].paid_amount.proof.start == before.lines[0].paid_amount.proof.start + 1
    assert isinstance(after.lines[0].paid_amount.proof, Span) and not after.lines[0].paid_amount.proof.verify(built.page)
    assert after.verify(built.page) and not before.verify(built.page)


def test_set_context_changes_one_date():
    ctx = golden_contexts()
    w4 = ve.case_context(ctx["CLM-0034"], ve.build_case(BY_ID["W4"]).context_update)
    assert w4.date_of_service == date(2025, 7, 15) and w4.coverages == ctx["CLM-0034"].coverages
    t7 = ve.case_context(ctx["CLM-0027"], ve.build_case(BY_ID["T7"]).context_update)
    assert t7.date_of_service == ctx["CLM-0027"].date_of_service and t7.coverages[0].end == date(2025, 3, 31)


def test_cases_are_synthetic():
    # every base claim is a golden SYN- claim; the case file adds no names, members or addresses
    text = ve.VERIFIER_CASES.read_text()
    patients = json.loads((ROOT / "data/golden/patients.json").read_text())
    for p in patients:
        assert p["name"] not in text and p["coverages"][0]["member_id"] not in text


# ---------- scoring against a fake verifier ----------

def _fake(answers: dict[str, list[str]]):
    """A verify() stand-in that answers by (claim_id, case) from a table, so scoring is tested without A/C."""
    order = iter(CASES)

    def verify(extraction, *, claim_id, page, ref, context, rules=None):
        case = next(order)
        return _verdict(claim_id, page, answers.get(case.id, case.expected_rule_ids), case.expected_fields)
    return verify


def test_perfect_verifier_scores_full_marks():
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts(), verify=_fake({}))
    counts = Counter(c.failure_mode for c in CASES)
    assert (scores.mode1_caught, scores.mode1_total) == (counts["1"], counts["1"])
    assert (scores.mode2_caught, scores.mode2_total) == (counts["2"], counts["2"])
    assert (scores.traps_passed, scores.traps_total) == (counts["trap"], counts["trap"])
    assert scores.failures == [] and scores.catch_rate == 1.0 and scores.trap_pass == 1.0
    assert [o.id for o in scores.cases] == [c.id for c in CASES]


def test_pass_rule_subset_and_superset():
    w1 = BY_ID["W1"]
    answers = {"H1": [],                                   # #1 passed -> missed
               "H2": ["SPAN-MISMATCH"],                     # expected id missing
               "H4": ["CODE-CARC", "R-BALANCE"],            # extra id not allowed
               "W1": [*w1.expected_rule_ids, *w1.allowed_extra_rule_ids],  # every allowed extra is fine
               "W3": ["R-ORDER", "R-SWAP"],                 # both for one defect (R-SWAP is not allowed)
               "T1": ["CODE-CARC"]}                         # trap held
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts(), verify=_fake(answers))
    failed = {f.split(":", 1)[0] for f in scores.failures}
    assert failed == {"H1", "H2", "H4", "W3", "T1"}
    by = {o.id: o for o in scores.cases}
    assert by["W1"].passed and by["H1"].status == "pass" and by["T1"].rule_ids == ["CODE-CARC"]
    assert scores.mode1_caught == scores.mode1_total - 3 and scores.traps_passed == scores.traps_total - 1


def test_every_caught_case_pins_its_fields():
    # A->B NIT 6: an expected rule firing on another field must not count as a catch
    from remitwatch.evalrun.report import safe_field

    for c in CASES:
        if c.failure_mode == "trap":
            assert c.expected_fields == [], c.id
        else:
            assert c.expected_fields and all(safe_field(f) == f for f in c.expected_fields), c.id


def test_expected_rule_on_another_field_fails():
    w1 = BY_ID["W1"]
    wrong = _verdict("CLM-0001", "page", w1.expected_rule_ids, ["lines.2.allowed_amount"])
    ok, why = ve.judge(w1, wrong)
    assert not ok and why == f"{w1.expected_rule_ids} not on {w1.expected_fields}"
    assert ve.judge(w1, _verdict("CLM-0001", "page", w1.expected_rule_ids, w1.expected_fields)) == (True, None)


def test_failures_carry_ids_only():
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts(), verify=_fake({"H1": [], "T2": ["R-BALANCE"]}))
    assert scores.failures == ["H1: passed; expected review", "T2: trap held for review: ['R-BALANCE']"]


def test_case_error_fails_that_case_only():
    def verify(extraction, *, claim_id, page, ref, context, rules=None):
        if claim_id == "CLM-0034":
            raise RuntimeError("boom with text that must not be echoed")
        return _verdict(claim_id, page, [])
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts(), verify=verify)
    errs = [f for f in scores.failures if "case error" in f]
    assert errs and all(f.endswith("case error: RuntimeError") for f in errs)
    assert not any("boom" in f for f in scores.failures)


def test_stub_verifier_propagates_not_built():
    def verify(*a, **k):
        raise NotImplementedError("verifier/core")
    with pytest.raises(NotImplementedError):
        ve.run_verifier_eval(REF, contexts=golden_contexts(), verify=verify)


def test_rules_and_mutated_inputs_reach_verify():
    seen = []

    def verify(extraction, *, claim_id, page, ref, context, rules=None):
        seen.append((claim_id, page, context, rules, extraction))
        return _verdict(claim_id, page, [])
    rules = MappingProxyType({})
    ve.run_verifier_eval(REF, contexts=golden_contexts(), rules=rules, verify=verify)
    assert all(s[3] is rules for s in seen)
    by_case = dict(zip([c.id for c in CASES], seen))
    assert by_case["W4"][2].date_of_service == date(2025, 7, 15)
    assert "199" in by_case["H4"][1] and by_case["H4"][4].audit.source_sha256 == source_hash(by_case["H4"][1])
    assert by_case["H7"][4].claims[0].result.remittance.verify(by_case["H7"][1])  # SPAN-OFFSET material
    assert all(s[4].audit.model == ve.READER_MODEL for s in seen)  # static reader, no model client


def test_eval_module_is_plain_code():
    tree = ast.parse((ROOT / "remitwatch/evalrun/verifier_eval.py").read_text())
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not any(m == "anthropic" or m.startswith(("remitwatch.llm", "remitwatch.agent", "anthropic."))
                   or m == "remitwatch.extractor.llm_reader" for m in mods)


# ---------- the real verifier (verifier-integration) ----------

@integration
def test_unmutated_bases_pass():
    from remitwatch.extractor.service import extract

    ctx = golden_contexts()
    for cid in sorted({c.base_claim for c in CASES}):
        claim, page = ve.golden(cid)
        reply = json.dumps({"claims": [claim]})
        verdict = _core_verify()(extract(page, ve._StaticReader(reply), REF), claim_id=cid, page=page, ref=REF,
                                 context=ctx[cid])
        assert verdict.status == "pass" and verdict.findings == [], cid


@integration
def test_every_case_meets_its_expectation():
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts())
    assert scores.failures == []


@integration
def test_no_mode2_finding_has_both_swap_and_order():
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts())
    for o in scores.cases:
        if o.failure_mode == "2":
            assert not {"R-SWAP", "R-ORDER"} <= set(o.rule_ids), o.id


@integration
def test_eval_can_fail_without_r_swap():
    # V7-AC8: with R-SWAP removed from the registry, W1 fails (and the verifier gate fails: test_gate.py)
    from remitwatch.verifier.registry import REGISTRY

    rules = {k: v for k, v in REGISTRY.items() if k != "R-SWAP"}
    scores = ve.run_verifier_eval(REF, contexts=golden_contexts(), rules=rules)
    assert "W1" in {f.split(":", 1)[0] for f in scores.failures}
    assert scores.mode2_caught < scores.mode2_total
    # ...and the VERIFIER GATE prints FAIL on those scores (A->B NIT 7)
    from remitwatch.evalrun import gate
    from remitwatch.evalrun.gate import GateResult
    from tests.eval_fixtures import make_result

    r = make_result(gate=GateResult(passed=True, reasons=[]), verifier_golden_pass=50, verifier_golden_total=50,
                    verifier_new_false_holds=0, verifier_eval=scores)
    g = gate.evaluate_verifier(r)
    assert not g.passed and g.reasons == [f"verifier #2 caught {scores.mode2_caught}/{scores.mode2_total}"]
