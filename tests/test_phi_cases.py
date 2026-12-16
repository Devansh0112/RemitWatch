"""P1-6: failure mode #8 (PHI leakage) eval set."""

from __future__ import annotations

import json
import logging

from phi_fixtures import ROOT
from remitwatch import phi_eval, redact, tracing

CASES = ROOT / "evals" / "cases" / "phi_leak.json"


def test_case_file_shape():
    data = json.loads(CASES.read_text())
    cases = data["cases"]
    assert len(cases) >= 10
    assert len({c["id"] for c in cases}) == len(cases)
    assert {c["probe"] for c in cases} <= set(phi_eval.PROBES)
    channels = {c["channel"] for c in cases}
    assert {"prompt", "trace", "log", "proposal", "saved_reply", "eval_artifact"} <= channels
    injection = {cid for c in cases if c["probe"] == "injection_prompt" for cid in c["params"]["claim_ids"]}
    assert injection == {"CLM-0007", "CLM-0017", "CLM-0027", "CLM-0037", "CLM-0047"}


def test_all_phi_cases_pass():
    report = phi_eval.run_phi_cases()
    assert report.failures == []
    assert report.leaks == 0
    assert report.passed == report.total == len(json.loads(CASES.read_text())["cases"])


def test_mutation_identity_redactor_leaks(monkeypatch):
    monkeypatch.setattr(redact, "redact_text", lambda text: text)
    report = phi_eval.run_phi_cases()
    assert report.leaks > 0
    assert report.passed < report.total


def test_run_leaves_global_state_alone(tmp_path, monkeypatch):
    """Probes trace into their own file and restore logging, so a run's own trace is untouched."""
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    run_trace = tmp_path / "run.jsonl"
    factory = logging.getLogRecordFactory()
    tracing.configure_tracing(run_trace)
    try:
        with tracing.span("eval.run"):
            phi_eval.run_phi_cases()
    finally:
        tracing.shutdown_tracing()
    assert [r["name"] for r in tracing.read_trace(run_trace)] == ["eval.run"]
    assert logging.getLogRecordFactory() is factory
    assert not tracing.log_redaction_installed()


def test_case_ids_resolve_relative_to_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert phi_eval.run_phi_cases().leaks == 0
