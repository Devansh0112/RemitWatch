"""P1-2 / P1-3 / PLAN 3.4: OTel spans exported to redacted JSONL."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from phi_fixtures import CANARY, CapturingClient, page, request
from remitwatch import redact, tracing
from remitwatch.llm import guard
from remitwatch.llm.types import LLMError
from trace_helpers import trace_file  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def _flush(path: Path) -> list[dict]:
    tracing.shutdown_tracing()
    return tracing.read_trace(path)


def test_spans_written_jsonl_with_parents(trace_file):
    with tracing.span("eval.run", run_id="r1"):
        with tracing.span("pipeline.case", claim_id="CLM-0001") as case:
            with tracing.span("extract", claim_id="CLM-0001"):
                pass
            case.set(status="ok", lines=2, ratio=0.5, held=False)
    rows = _flush(trace_file)
    assert [r["name"] for r in rows] == ["extract", "pipeline.case", "eval.run"]
    for line in trace_file.read_text().splitlines():
        assert set(json.loads(line)) == {"trace_id", "span_id", "parent_id", "name", "start_ns", "end_ns",
                                         "status", "attributes"}
    by_name = {r["name"]: r for r in rows}
    assert by_name["eval.run"]["parent_id"] is None
    assert by_name["pipeline.case"]["parent_id"] == by_name["eval.run"]["span_id"]
    assert by_name["extract"]["parent_id"] == by_name["pipeline.case"]["span_id"]
    assert len({r["trace_id"] for r in rows}) == 1
    ids = {r["span_id"] for r in rows}
    assert all(r["parent_id"] in ids for r in rows if r["parent_id"] is not None)
    case_attrs = by_name["pipeline.case"]["attributes"]
    assert case_attrs == {"claim_id": "CLM-0001", "status": "ok", "lines": 2, "ratio": 0.5, "held": False}
    assert all(r["status"] == "ok" and r["end_ns"] >= r["start_ns"] for r in rows)


def test_attrs_are_redacted(trace_file):
    with tracing.span("x", claim_id="CLM-0003") as sp:
        sp.set(name="SYN-X Y", member=CANARY["member_id"], phone=CANARY["phone"])
    (row,) = _flush(trace_file)
    text = trace_file.read_text()
    assert row["attributes"]["name"] == "[NAME]"
    assert row["attributes"]["claim_id"] == "CLM-0003"
    for raw in ("SYN-X", CANARY["member_id"], CANARY["phone"]):
        assert raw not in text


def test_redactor_called_on_every_str_attribute_twice(trace_file, monkeypatch):
    """P1-1 AC4: spy proves each str attribute is redacted in SpanHandle.set AND again in the exporter."""
    seen: list[str] = []
    real = redact.redact_text

    def spy(text):
        seen.append(text)
        return real(text)

    monkeypatch.setattr(redact, "redact_text", spy)
    with tracing.span("x", a="one") as sp:
        sp.set(b="two", n=3)
    _flush(trace_file)
    assert seen.count("one") == 2 and seen.count("two") == 2
    assert "x" in seen  # span name re-checked by the exporter


def test_redactor_raises_span_dropped(trace_file, monkeypatch):
    with tracing.span("kept", claim_id="CLM-0001"):
        pass

    def boom(text):
        raise redact.RedactionError("boom")

    monkeypatch.setattr(redact, "redact_text", boom)
    with tracing.span("dropped") as sp:
        sp.set(name="SYN-Raw Value")
    monkeypatch.undo()
    rows = _flush(trace_file)
    assert [r["name"] for r in rows] == ["kept"]
    assert "SYN-Raw" not in trace_file.read_text()


def test_redactor_raises_only_in_exporter_span_dropped(trace_file, monkeypatch):
    real = redact.redact_text

    def fails_second_time(text):  # set() passes, exporter pass fails
        if text == "[NAME]":
            raise RuntimeError("exporter-side failure")
        return real(text)

    monkeypatch.setattr(redact, "redact_text", fails_second_time)
    with tracing.span("dropped") as sp:
        sp.set(name="SYN-Raw Value")
    rows = _flush(trace_file)
    assert rows == []


def test_disabled_when_unconfigured_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    assert tracing.configure_tracing() is None
    with tracing.span("x", claim_id="CLM-0001") as sp:
        sp.set(n=1)
        sp.fail(ValueError("v"))
    tracing.shutdown_tracing()
    assert list(tmp_path.rglob("*")) == []


def test_env_var_configures(tmp_path, monkeypatch):
    path = tmp_path / "env.jsonl"
    monkeypatch.setenv(tracing.TRACE_ENV, str(path))
    try:
        assert tracing.configure_tracing() == path
        with tracing.span("x"):
            pass
    finally:
        tracing.shutdown_tracing()
    assert [r["name"] for r in tracing.read_trace(path)] == ["x"]


def test_exception_message_redacted(trace_file):
    src = page("CLM-0001")
    with pytest.raises(RuntimeError):
        with tracing.span("extract", claim_id="CLM-0001"):
            raise RuntimeError(f"reader failed on page:\n{src}")
    with tracing.span("agent.run", claim_id="CLM-0001") as sp:
        sp.fail(ValueError(f"bad {CANARY['name']}"), status="model_error")
    rows = {r["name"]: r for r in _flush(trace_file)}
    text = trace_file.read_text()
    assert rows["extract"]["status"] == "error"
    assert rows["extract"]["attributes"]["error.type"] == "RuntimeError"
    assert "[NAME]" in rows["extract"]["attributes"]["error.message"]
    assert rows["agent.run"]["status"] == "model_error"
    assert "SYN-" not in text and "M000001" not in text


def test_non_scalar_attribute_rejected(trace_file):
    with tracing.span("x") as sp:
        with pytest.raises(TypeError):
            sp.set(page={"a": 1})
        sp.set(skipped=None)
    (row,) = _flush(trace_file)
    assert row["attributes"] == {}


def test_guard_opens_llm_span(trace_file):
    client = guard.RedactingClient(CapturingClient(), guard.PromptLog())
    client.complete(request(page("CLM-0001"), purpose="extract", case_id="CLM-0001"))
    client.complete(request("hi", purpose="explain", case_id="CLM-0019#L1#CO-97"))
    rows = _flush(trace_file)
    assert [r["name"] for r in rows] == ["llm.extract", "llm.explain"]
    a = rows[0]["attributes"]
    assert a["claim_id"] == "CLM-0001" and a["model"] == "claude-opus-5-5"
    assert a["input_tokens"] == 11 and a["output_tokens"] == 7 and a["stop_reason"] == "end_turn"
    assert rows[1]["attributes"]["claim_id"] == "CLM-0019"


def test_guard_failure_span_is_error(trace_file, monkeypatch):
    monkeypatch.setattr(redact, "redact_request", lambda r: (_ for _ in ()).throw(redact.RedactionError("x")))
    with pytest.raises(LLMError):
        guard.RedactingClient(CapturingClient()).complete(request("x"))
    monkeypatch.undo()
    (row,) = _flush(trace_file)
    assert row["name"] == "llm.extract" and row["status"] == "error"


def test_own_provider_not_global(trace_file):
    from opentelemetry import trace as otel_trace

    assert tracing._provider is not None
    assert otel_trace.get_tracer_provider() is not tracing._provider


def test_no_open_traces_outside_exporter():
    """P1-3 AC3: only the exporter in tracing.py writes trace files; no third-party exporter anywhere."""
    offenders = []
    for py in (ROOT / "remitwatch").rglob("*.py"):
        text = py.read_text()
        if py.name != "tracing.py" and re.search(r"open\([^)]*trace|JsonlSpanExporter|SpanExporter", text):
            offenders.append(str(py))
        if "opentelemetry.exporter" in text or "set_tracer_provider" in text:
            offenders.append(str(py))
    assert offenders == []
    assert "opentelemetry.exporter" not in (ROOT / "pyproject.toml").read_text()


def test_phi_keyed_attributes_redacted_by_key(trace_file):
    """A bare DOB has no label for the text redactor; the attribute key is the label."""
    with tracing.span("x") as sp:
        sp.set(dob=CANARY["dob"], patient_dob="1999-09-09", date_of_service="2025-10-18")
    (row,) = _flush(trace_file)
    assert row["attributes"] == {"dob": "[DOB]", "patient_dob": "[DOB]", "date_of_service": "2025-10-18"}


def test_guard_llm_span_attribute_contract(trace_file):
    """P1-2 AC2 (Elena's table): llm.* spans carry stage, claim_id, instructions_version, model, tokens."""
    from remitwatch.agent.models import EXPLAINER_INSTRUCTIONS_VERSION as EXP
    from remitwatch.extractor.readers import INSTRUCTIONS_VERSION as EXT

    client = guard.RedactingClient(CapturingClient(), guard.PromptLog())
    client.complete(request(page("CLM-0003"), purpose="extract", case_id="CLM-0003"))
    client.complete(request("why", purpose="explain", case_id="CLM-0003#L1#CO-197"))
    ext, exp = _flush(trace_file)
    assert (ext["name"], exp["name"]) == ("llm.extract", "llm.explain")
    for row, purpose, version in ((ext, "extract", EXT), (exp, "explain", EXP)):
        a = row["attributes"]
        assert a["stage"] == purpose
        assert a["claim_id"] == "CLM-0003"
        assert a["instructions_version"] == version
        assert a["model"] == "claude-opus-5-5"
        assert a["input_tokens"] == 11 and a["output_tokens"] == 7
        assert "source_sha256" not in a
    assert (EXT, EXP) == ("2026-12-15.1", "2026-12-15.e1")
