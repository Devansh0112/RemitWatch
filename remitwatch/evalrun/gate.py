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
