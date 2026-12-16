"""The explainer's two read-only tools (P2-2) and the no-framework / no-write-tool rule (P2-1 AC1)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from remitwatch.agent import tools
from tests import agent_fixtures as fx

ON = date(2025, 3, 3)


@pytest.fixture(scope="module")
def store():
    return fx.store()


def test_exactly_two_read_tools(store):
    registry = tools.build_tools(store, fx.ref(), ON)
    assert set(registry) == {"get_claim_context", "lookup_reason_code"} == set(tools.TOOL_NAMES)
    for name, tool in registry.items():
        assert tool.name == name == tool.spec.name
        assert tool.read_only is True
        assert tool.spec.input_schema["type"] == "object"
        assert tool.spec.input_schema["additionalProperties"] is False
    assert registry["get_claim_context"].run({"claim_id": "CLM-0003"})["claim_id"] == "CLM-0003"
    assert registry["lookup_reason_code"].run({"code": "197"})["kind"] == "carc"
    assert registry["get_claim_context"].run({"wrong": 1}) == {"error": "bad_arguments"}
    assert registry["lookup_reason_code"].run({}) == {"error": "bad_arguments"}


def test_context_keys_allowlist_no_phi(store):
    out = tools.get_claim_context(store, "CLM-0003")
    assert set(out) == {"claim_id", "payer_id", "date_of_service", "submitted_date", "prior_auth_number",
                        "lines", "match", "spans"}
    for line in out["lines"]:
        assert set(line) == {"line_number", "cpt", "icd10", "modifiers", "units", "billed_amount"}
    text = json.dumps(out)  # must be JSON-serialisable as-is
    for banned in ("patient_ref", "PT-0", "provider_npi", "0000000102", "SYN-", "M000003", '"name"', "dob",
                   "member_id", "PO BOX", "MAIN ST", "1-800"):
        assert banned not in text, banned
    assert out["match"]["status"] == "denied"
    assert out["spans"]["L1.adj1.carc"] == "197"


def test_context_unknown_claim_not_found(store):
    assert tools.get_claim_context(store, "CLM-9999") == {"error": "not_found"}


def test_lookup_carc_rarc_not_found():
    ref = fx.ref()
    assert tools.lookup_reason_code(ref, "197", ON) == {
        "code": "197", "kind": "carc", "label": ref.carc("197", on=ON).label, "category": "prior_auth"}
    out = tools.lookup_reason_code(ref, "M80", ON)
    assert out == {"code": "M80", "kind": "rarc", "rarc_kind": "supplemental", "label": ref.rarc("M80", on=ON).label}
    assert tools.lookup_reason_code(ref, "ZZ9", ON) == {"code": "ZZ9", "kind": "not_found"}
    assert tools.lookup_reason_code(ref, "", ON) == {"code": "", "kind": "not_found"}


def test_span_paths(store):
    spans = store.spans("CLM-0019")
    page = store.page("CLM-0019")
    assert {"claim_id", "payer_claim_control_number", "L1.cpt", "L1.billed_amount", "L1.paid_amount",
            "L1.adj1.group_code", "L1.adj1.carc", "L1.adj1.amount", "L1.rarc1"} <= set(spans)
    assert spans["L1.adj1.carc"].text == "97" and spans["L1.rarc1"].text == "M80"
    assert spans["claim_id"].text == "CLM-0019"
    for path, s in spans.items():
        assert s.verify(page), path
    for cid, _ in fx.DENIED_LINES:
        p = store.page(cid)
        assert all(s.verify(p) for s in store.spans(cid).values()), cid
    assert store.spans("CLM-9999") == {}


def test_no_agent_framework_and_no_write_tools():
    root = Path(__file__).resolve().parent.parent
    banned = re.compile(r"langchain|langgraph|crewai|autogen|llama_index|openai\.agents", re.I)
    files = [root / "pyproject.toml", *sorted((root / "remitwatch").rglob("*.py"))]
    hits = [str(f) for f in files if banned.search(f.read_text(encoding="utf-8"))]
    assert hits == []
    # Every tool name the agent package can reach is one of the two reads.
    store = fx.store()
    assert set(tools.build_tools(store, fx.ref(), ON)) == tools.TOOL_NAMES
    agent_src = "\n".join(p.read_text() for p in (root / "remitwatch" / "agent").glob("*.py"))
    declared = set(re.findall(r'Tool\(\s*name="([a-z_]+)"', agent_src))
    assert declared == set(tools.TOOL_NAMES)
    # No proposal is ever marked approved by agent code (P2-3 AC1).
    assert not re.search(r"\bapproved\b", agent_src)
