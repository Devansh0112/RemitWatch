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
        line = report.stdout_lines(res)[-1]
        assert line.startswith("GATE 1: FAIL (") and "explain completed 0/9" in line
    # live still does not gate the explain RATE once all 9 completed
    assert gate.evaluate(make_result(mode="live", explain_pass_rate=0.5)).passed is True


def test_failed_phi_case_fails_even_without_leaks():
    r = gate.evaluate(make_result(phi_leaks=0, phi_cases_failed=1))
    assert r.passed is False and r.reasons == ["phi cases failed 1"]


def test_phi_scan_error_fails():
    r = gate.evaluate(make_result(phi_scan_error="RuntimeError"))
    assert r.passed is False and r.reasons == ["phi scan error"]
