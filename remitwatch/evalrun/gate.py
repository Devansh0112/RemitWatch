"""Gate 1 (D6). Thresholds are fixed; nobody edits them.

Any gated stage that did not run (score None) fails the gate with "<stage> not run", in both modes,
so a run against stubs can never PASS. A run over fewer than the 50 golden cases cannot PASS either.
Derrick's ruling (DECISIONS.md): every denied line must end with a completed, pending_approval proposal
(9/9) in BOTH modes; live still does not gate the explain RATE (D6). Any failed #8 PHI case fails the gate,
whether or not it leaked.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from remitwatch.models import _Strict

if TYPE_CHECKING:
    from remitwatch.evalrun.pipeline import RunResult

GATE_CASES = 50
THRESHOLDS = {
    "extraction_wrong_passed": 0,
    "extraction_wrong_blank": 0,
    "field_accuracy": 0.99,
    "match_accuracy_claims": 1.0,      # fixture only
    "explain_pass_rate": 1.0,          # fixture only (live must still have run)
    "phi_leaks": 0,
    "runaway_pass": 1.0,
    "extraction_held_share": 0.02,     # live only
}


class GateResult(_Strict):
    passed: bool
    reasons: list[str]


def evaluate(result: RunResult) -> GateResult:
    # a replay reproduces a recorded live run, so it is judged by the live rules
    s, live, t = result.scores, result.mode in ("live", "replay"), THRESHOLDS
    reasons: list[str] = []
    if result.cases != GATE_CASES:
        reasons.append(f"partial run ({result.cases}/{GATE_CASES} cases)")
    if s.extraction_wrong_passed != t["extraction_wrong_passed"]:
        reasons.append(f"wrong passed {s.extraction_wrong_passed} != 0")
    if s.extraction_wrong_blank != t["extraction_wrong_blank"]:
        reasons.append(f"wrong blank {s.extraction_wrong_blank} != 0")
    if s.field_accuracy < t["field_accuracy"]:
        reasons.append(f"field accuracy {s.field_accuracy:.4f} < {t['field_accuracy']}")
    if live and s.extraction_held_share > t["extraction_held_share"]:
        reasons.append(f"held share {s.extraction_held_share:.4f} > {t['extraction_held_share']}")
    if not live and s.match_accuracy_claims < t["match_accuracy_claims"]:
        reasons.append(f"match accuracy (claims) {s.match_accuracy_claims:.4f} < 1.0")
    if s.explain_pass_rate is None:
        reasons.append("explain not run")
    elif not live and s.explain_pass_rate < t["explain_pass_rate"]:
        reasons.append(f"explain pass rate {s.explain_pass_rate:.4f} < 1.0")
    if s.explain_pass_rate is not None and (s.explain_completed is None or s.explain_total is None
                                            or s.explain_completed < s.explain_total):
        reasons.append(f"explain completed {s.explain_completed}/{s.explain_total}")
    if s.runaway_pass is None:
        reasons.append("runaway not run")
    elif s.runaway_pass < t["runaway_pass"]:
        reasons.append(f"runaway pass {s.runaway_pass:.4f} < 1.0")
    if s.phi_leaks is None:
        reasons.append("phi scan not run")
    elif s.phi_leaks != t["phi_leaks"]:
        reasons.append(f"phi leaks {s.phi_leaks} != 0")
    if s.phi_leaks is not None and s.phi_cases_failed:
        reasons.append(f"phi cases failed {s.phi_cases_failed}")
    if s.phi_scan_error is not None:
        reasons.append("phi scan error")
    if s.replay_allow_drift:
        reasons.append("not gate-eligible (--allow-drift)")
    elif s.replay_drift:
        reasons.append(f"replay drift {s.replay_drift}")
    for why in s.replay_ineligible:
        reasons.append(f"not gate-eligible ({why})")
    if s.replay_missing:
        reasons.append(f"replay missing {s.replay_missing}")
    return GateResult(passed=not reasons, reasons=reasons)


# ---------- VERIFIER GATE (Verifier PLAN section 7; BACKLOG section 5) ----------
# GV1 golden 50/50 pass, 0 new false holds, GATE 1 PASS; GV3 every #1 and #2 case caught (>= 8 each);
# GV4 every trap passes (>= 4); GV5 phi leaks 0, no scan error, cost 0. GV2 (live recording replay): the same
# checks with drift 0, while GATE 1's replay verdict is reported, not required (OD8). GV6 (make test, docs, PR)
# is checked outside the run. None (not run) always fails.
VERIFIER_MIN_CASES = {"1": 8, "2": 8, "trap": 4}


def evaluate_verifier(result: RunResult) -> GateResult:
    s = result.scores
    reasons: list[str] = []
    if s.verifier_golden_pass is None or s.verifier_golden_total is None or s.verifier_new_false_holds is None:
        reasons.append("verifier not run")
    else:
        if s.verifier_golden_total != GATE_CASES or s.verifier_golden_pass != s.verifier_golden_total:
            reasons.append(f"verifier golden pass {s.verifier_golden_pass}/{GATE_CASES}")
        if s.verifier_new_false_holds != 0:
            reasons.append(f"verifier new false holds {s.verifier_new_false_holds}")
    ev = s.verifier_eval
    if ev is None:
        reasons.append("verifier eval not run")
    else:
        for label, done, total, minimum in (("#1 caught", ev.mode1_caught, ev.mode1_total, VERIFIER_MIN_CASES["1"]),
                                            ("#2 caught", ev.mode2_caught, ev.mode2_total, VERIFIER_MIN_CASES["2"]),
                                            ("traps passed", ev.traps_passed, ev.traps_total,
                                             VERIFIER_MIN_CASES["trap"])):
            if total < minimum:
                reasons.append(f"verifier {label} {done}/{total} (< {minimum} cases)")
            elif done != total:
                reasons.append(f"verifier {label} {done}/{total}")
    if result.mode == "fixture" and not result.gate.passed:   # GV1: GATE 1 (fixture) still PASS
        reasons.append("GATE 1 not PASS")
    if result.mode == "replay":  # GV2 (reported, OD8): GATE 1 replay is reported only, but the replay itself must
        if s.replay_allow_drift:  # be complete, eligible and drift-free, exactly as GATE 1 fails it closed
            reasons.append("not gate-eligible (--allow-drift)")
        elif s.replay_drift:
            reasons.append(f"replay drift {s.replay_drift}")
        for why in s.replay_ineligible:
            reasons.append(f"not gate-eligible ({why})")
        if s.replay_missing:
            reasons.append(f"replay missing {s.replay_missing}")
    if s.phi_leaks is None:
        reasons.append("phi scan not run")
    elif s.phi_leaks != 0:
        reasons.append(f"phi leaks {s.phi_leaks}")
    if s.phi_cases_failed:  # every mode: a failed #8 PHI case fails the gate even with 0 leaks
        reasons.append(f"phi cases failed {s.phi_cases_failed}")
    if s.phi_scan_error is not None:
        reasons.append("phi scan error")
    if result.cost_usd is None:
        reasons.append("cost unsourced")
    elif result.cost_usd != 0:
        reasons.append(f"cost {result.cost_usd:.4f} != 0")
    return GateResult(passed=not reasons, reasons=reasons)
