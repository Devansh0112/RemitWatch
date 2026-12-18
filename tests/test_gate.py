from remitwatch.evalrun import gate
from tests.eval_fixtures import make_result


def test_thresholds_d6():
    assert gate.THRESHOLDS == {
        "extraction_wrong_passed": 0, "extraction_wrong_blank": 0, "field_accuracy": 0.99,
        "match_accuracy_claims": 1.0, "explain_pass_rate": 1.0, "phi_leaks": 0, "runaway_pass": 1.0,
        "extraction_held_share": 0.02,
    }
    assert gate.evaluate(make_result()).passed is True
    assert gate.evaluate(make_result(field_accuracy=0.99)).passed is True
    assert gate.evaluate(make_result(field_accuracy=0.9899)).passed is False
    assert gate.evaluate(make_result(match_accuracy_claims=0.98)).passed is False
    assert gate.evaluate(make_result(explain_pass_rate=8 / 9)).passed is False
    assert gate.evaluate(make_result(extraction_wrong_passed=1)).passed is False
    assert gate.evaluate(make_result(extraction_wrong_blank=1)).passed is False
    assert gate.evaluate(make_result(phi_leaks=1)).passed is False
    assert gate.evaluate(make_result(runaway_pass=5 / 6)).passed is False


def test_live_adds_held_share():
    assert gate.evaluate(make_result(extraction_held_share=0.5)).passed is True  # fixture: not gated
    assert gate.evaluate(make_result(mode="live", extraction_held_share=0.02)).passed is True
    r = gate.evaluate(make_result(mode="live", extraction_held_share=0.0201))
    assert r.passed is False and r.reasons == ["held share 0.0201 > 0.02"]
    # live reports match/explain rates without gating them
    assert gate.evaluate(make_result(mode="live", match_accuracy_claims=0.5, explain_pass_rate=0.5)).passed is True


def test_fail_reasons():
    r = gate.evaluate(make_result(explain_pass_rate=None, explain_passed=None, explain_total=None,
                                  phi_leaks=None, runaway_pass=None, runaway_passed=None, runaway_total=None))
    assert r.passed is False
    assert r.reasons == ["explain not run", "runaway not run", "phi scan not run"]
    r = gate.evaluate(make_result(field_accuracy=0.5, extraction_wrong_passed=2))
    assert r.reasons == ["wrong passed 2 != 0", "field accuracy 0.5000 < 0.99"]


def test_not_run_never_passes_in_any_mode():
    for mode in ("fixture", "live"):
        for stage in (dict(explain_pass_rate=None), dict(phi_leaks=None), dict(runaway_pass=None)):
            assert gate.evaluate(make_result(mode=mode, **stage)).passed is False, (mode, stage)


def test_partial_run_never_passes():
    res = make_result()
    res = res.model_copy(update={"cases": 3})
    r = gate.evaluate(res)
    assert r.passed is False and "partial run (3/50 cases)" in r.reasons


def test_explain_must_complete_all_denied_lines_in_both_modes():
    from remitwatch.evalrun import report

    for mode in ("fixture", "live"):
        res = make_result(mode=mode, explain_completed=0, explain_pass_rate=0.0, explain_passed=0)
        res = res.model_copy(update={"gate": gate.evaluate(res)})
        assert res.gate.passed is False
        assert "explain completed 0/9" in res.gate.reasons
        line = report.gate_line(res)
        assert line in report.stdout_lines(res)
        assert line.startswith("GATE 1: FAIL (") and "explain completed 0/9" in line
    # live still does not gate the explain RATE once all 9 completed
    assert gate.evaluate(make_result(mode="live", explain_pass_rate=0.5)).passed is True


def test_failed_phi_case_fails_even_without_leaks():
    r = gate.evaluate(make_result(phi_leaks=0, phi_cases_failed=1))
    assert r.passed is False and r.reasons == ["phi cases failed 1"]


def test_phi_scan_error_fails():
    r = gate.evaluate(make_result(phi_scan_error="RuntimeError"))
    assert r.passed is False and r.reasons == ["phi scan error"]


# ---------- VERIFIER GATE (GV1, GV3, GV4, GV5; GATE 1 thresholds untouched) ----------

def _ev(m1=(13, 13), m2=(14, 14), traps=(11, 11)):
    from remitwatch.evalrun.verifier_eval import VerifierEvalScores

    return VerifierEvalScores(mode1_caught=m1[0], mode1_total=m1[1], mode2_caught=m2[0], mode2_total=m2[1],
                              traps_passed=traps[0], traps_total=traps[1], failures=[])


def _vres(gate1=True, **over):
    from remitwatch.evalrun.gate import GateResult

    base = dict(verifier_golden_pass=50, verifier_golden_total=50, verifier_new_false_holds=0, verifier_eval=_ev())
    return make_result(gate=GateResult(passed=gate1, reasons=[] if gate1 else ["x"]), **{**base, **over})


def test_verifier_gate_passes():
    assert gate.evaluate_verifier(_vres()).passed is True


def test_verifier_gate_not_run_never_passes():
    r = gate.evaluate_verifier(make_result())
    assert r.passed is False and r.reasons == ["verifier not run", "verifier eval not run"]


def test_verifier_gate_reasons():
    cases = [
        (dict(verifier_golden_pass=49), "verifier golden pass 49/50"),
        (dict(verifier_golden_pass=10, verifier_golden_total=10), "verifier golden pass 10/50"),
        (dict(verifier_new_false_holds=1), "verifier new false holds 1"),
        (dict(verifier_eval=_ev(m1=(12, 13))), "verifier #1 caught 12/13"),
        (dict(verifier_eval=_ev(m1=(7, 7))), "verifier #1 caught 7/7 (< 8 cases)"),
        (dict(verifier_eval=_ev(m2=(13, 14))), "verifier #2 caught 13/14"),
        (dict(verifier_eval=_ev(traps=(10, 11))), "verifier traps passed 10/11"),
        (dict(verifier_eval=_ev(traps=(3, 3))), "verifier traps passed 3/3 (< 4 cases)"),
        (dict(phi_leaks=1), "phi leaks 1"),
        (dict(phi_leaks=None), "phi scan not run"),
        (dict(phi_scan_error="X"), "phi scan error"),
        (dict(phi_cases_failed=1), "phi cases failed 1"),
    ]
    for over, reason in cases:
        r = gate.evaluate_verifier(_vres(**over))
        assert r.passed is False and reason in r.reasons, (over, r.reasons)
    r = gate.evaluate_verifier(_vres(gate1=False))
    assert r.reasons == ["GATE 1 not PASS"]


def test_verifier_gate_needs_zero_cost():
    from decimal import Decimal

    r = gate.evaluate_verifier(_vres().model_copy(update={"cost_usd": Decimal("0.01")}))
    assert r.reasons == ["cost 0.0100 != 0"]
    assert gate.evaluate_verifier(_vres().model_copy(update={"cost_usd": None})).reasons == ["cost unsourced"]


def test_gate1_thresholds_untouched_by_verifier():
    # a failing verifier never changes GATE 1
    assert gate.evaluate(_vres(verifier_golden_pass=0, verifier_eval=_ev(m1=(0, 13)))).passed is True


def _replay(gate1_reasons=("explain 8/9",), **scores):
    from remitwatch.evalrun.gate import GateResult

    base = _vres().model_copy(update={"mode": "replay", "gate": GateResult(passed=False, reasons=list(gate1_reasons))})
    return base.model_copy(update={"scores": base.scores.model_copy(update=scores)})


def test_verifier_gate_on_replay_reports_gate1_and_needs_no_drift():
    # GATE 1's replay verdict is reported, not required (OD8): an explain miss alone does not fail the VERIFIER GATE
    assert gate.evaluate_verifier(_replay()).passed is True
    assert gate.evaluate_verifier(_replay(replay_drift=2)).reasons == ["replay drift 2"]


def test_verifier_gate_on_replay_fails_closed_like_gate1():
    # a truncated recording, an ineligible replay or a failed PHI case never prints VERIFIER GATE: PASS
    r = gate.evaluate_verifier(_replay(["replay missing 1"], replay_missing=1))
    assert r.passed is False and r.reasons == ["replay missing 1"]
    r = gate.evaluate_verifier(_replay(["x"], replay_ineligible=["recorded with another prompt"]))
    assert r.reasons == ["not gate-eligible (recorded with another prompt)"]
    r = gate.evaluate_verifier(_replay(phi_cases_failed=2))
    assert r.reasons == ["phi cases failed 2"]
