"""P1-4: the PHI scanner over traces, run outputs and outbound prompts."""

from __future__ import annotations

import json
from pathlib import Path

from phi_fixtures import CANARY, ROOT, all_pages, canary_text, canary_values
from remitwatch import phi_scan, redact, tracing
from remitwatch.extractor.readers import SYSTEM_PROMPT
from remitwatch.extractor.reply import reply_schema
from remitwatch.llm.guard import PromptLog, RedactingClient
from phi_fixtures import CapturingClient, request

CLASSES = {"name", "dob", "member_id", "address", "phone"}
PATIENTS = json.loads((ROOT / "data" / "golden" / "patients.json").read_text())


def _kinds(text: str) -> set[str]:
    return {h.kind for h in phi_scan.scan_run([], [text])}


def test_self_test_five_classes():
    hits = phi_scan.self_test()
    assert len(hits) == 5
    assert {h.kind for h in hits} == CLASSES
    assert {h.kind for h in phi_scan.scan_run([], [canary_text()])} == CLASSES


def test_hits_never_contain_value(tmp_path):
    f = tmp_path / "out.txt"
    f.write_text(canary_text() + all_pages()["CLM-0001"])
    hits = phi_scan.scan_run([f], [canary_text()])
    assert hits
    rendered = repr(hits) + str(hits) + "".join(str(h) for h in hits) + json.dumps([h.__dict__ for h in hits])
    for value in [*canary_values(), "SYN-FISCHER", "MORGAN", "M000001"]:
        assert value not in rendered, value
    h = hits[0]
    assert set(h.__dict__) == {"source", "line", "kind"}
    assert str(h) == f"{h.source}:{h.line}: {h.kind}"


def test_allowlist_d11():
    header = ("PO BOX 4400  SPRINGFIELD IL 62701\nCUSTOMER SERVICE 1-800-555-0140\n"
              "          120 MAIN ST, SPRINGFIELD, IL 62704\n2200 Harbor Way, Suite 300, Portland, OR 97201\n"
              "Questions about this statement? Call 1-800-555-0190 or write to the address above.\n")
    assert phi_scan.scan_run([], [header]) == []
    assert _kinds("Call 1-800-555-0123") == {"phone"}
    assert _kinds("lives at 500 Oak St") == {"address"}


def test_canary_detected_raw():
    """Positive control: every raw canary value, alone, is a hit."""
    for value, kind in zip(canary_values(), ["name", "dob", "member_id", "address", "phone"]):
        assert kind in _kinds(f"x {value} y"), value
    for variant in ("SYN-TESTPATIENT, CANARY", "Testpatient", "09/09/1999", "19990909", "Sep 9, 1999"):
        assert _kinds(variant), variant


def test_golden_patient_identifiers_detected():
    for p in PATIENTS:
        first, last = p["name"].removeprefix("SYN-").split(" ")
        y, m, d = p["dob"].split("-")
        assert "name" in _kinds(p["name"])
        assert "name" in _kinds(f"{last.upper()}, {first.upper()}")
        assert "name" in _kinds(f"note about {last.lower()}")
        for dob in (p["dob"], f"{m}/{d}/{y}", f"{m}/{d}/{y[2:]}", f"{y}{m}{d}"):
            assert "dob" in _kinds(f"born {dob}"), dob
        for cov in p["coverages"]:
            assert "member_id" in _kinds(cov["member_id"])
    assert "dob" in _kinds("Dec 12, 1994")


def test_trace_scan_fails_on_planted_canary(tmp_path, monkeypatch):
    """A canary that gets past redaction into a real trace file is found (redaction off -> scan fails)."""
    path = tmp_path / "t.jsonl"
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    tracing.configure_tracing(path)
    try:
        with monkeypatch.context() as m:
            m.setattr(redact, "redact_text", lambda text: text)
            with tracing.span("pipeline.case", claim_id="CLM-0001") as sp:
                sp.set(note=f"member {CANARY['member_id']}")
    finally:
        tracing.shutdown_tracing()
    hits = phi_scan.scan_run([path], [])
    assert [(h.source, h.line, h.kind) for h in hits] == [(str(path), 1, "member_id")]


def test_redacted_trace_scans_clean(tmp_path, monkeypatch):
    path = tmp_path / "t.jsonl"
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    tracing.configure_tracing(path)
    try:
        with tracing.span("pipeline.case", claim_id="CLM-0001") as sp:
            sp.set(note=canary_text())
    finally:
        tracing.shutdown_tracing()
    assert path.read_text()
    assert phi_scan.scan_run([path], []) == []


def test_raw_pages_hit_redacted_pages_and_prompt_clean():
    pages = all_pages()
    for cid, src in pages.items():
        assert {"name", "member_id"} <= _kinds(src), cid
    log = PromptLog()
    client = RedactingClient(CapturingClient(), log)
    for cid, src in pages.items():
        req = request(f"<remittance>\n{src}</remittance>", case_id=cid)
        client.complete(req.model_copy(update={"system": SYSTEM_PROMPT}))
    texts = log.texts()  # JSON dumps: newlines are escaped, so the scanner must decode them
    assert phi_scan.scan_run([], texts) == []
    assert phi_scan.scan_run([], [json.dumps(reply_schema())]) == []
    raw = [request(src).model_dump_json() for src in pages.values()]
    assert len(phi_scan.scan_run([], raw)) >= 100


def test_recorded_replies_have_no_phi():
    runs = sorted((ROOT / "data" / "eobs" / "runs").glob("*/CLM-*.json"))
    assert len(runs) >= 50
    assert phi_scan.scan_run(runs, []) == []


def test_scan_run_dirs_missing_and_order(tmp_path):
    out = tmp_path / "out" / "run1"
    out.mkdir(parents=True)
    (out / "proposals.jsonl").write_text(json.dumps({"explanation": f"for {CANARY['name']}"}) + "\n")
    (out / "clean.txt").write_text("CLM-0001 CO-45 58.00\n")
    hits = phi_scan.scan_run([tmp_path / "out", tmp_path / "missing.jsonl"], ["ok", f"call {CANARY['phone']}"])
    assert [(Path(h.source).name if "/" in h.source else h.source, h.kind) for h in hits] == [
        ("proposals.jsonl", "name"), ("text[1]", "phone")]


SIG = "EqQBCkYIBxgCKkBz/M123456+aWduYXR1cmUrL3ZhbHVlPT0=="  # base64-ish; "/M123456+" would hit raw


def test_genuine_thinking_signature_not_scanned():
    """Only a signature that belongs to a thinking block AND looks like an opaque blob is skipped."""
    single = json.dumps({"messages": [{"content": [{"type": "thinking", "thinking": "CO-197", "signature": SIG}]}]})
    assert phi_scan.scan_run([], [single]) == []
    pretty = json.dumps({"content": [{"type": "thinking", "thinking": "ok", "signature": SIG}]}, indent=2)
    assert phi_scan.scan_run([], [pretty]) == []
    leak = json.dumps({"type": "thinking", "thinking": f"about {CANARY['name']}", "signature": SIG})
    assert {h.kind for h in phi_scan.scan_run([], [leak])} == {"name"}


def test_signature_key_alone_is_scanned(tmp_path):
    """Review r4 (Chloe): no blind spot by key name or line prefix."""
    assert _kinds(json.dumps({"signature": CANARY["name"]})) == {"name"}
    assert _kinds(json.dumps({"form": "CMS-1500", "signature": CANARY["name"]})) == {"name"}
    assert _kinds('note:\n  "signature": "SYN-Canary Testpatient"\nend') == {"name"}
    assert _kinds(json.dumps({"type": "thinking", "thinking": "x", "signature": CANARY["name"]})) == {"name"}
    assert _kinds(json.dumps({"type": "other", "signature": "abc/M999999+def"})) == {"member_id"}
    f = tmp_path / "notes.txt"
    f.write_text('header\n  "signature": "M999999"\n')
    assert [h.kind for h in phi_scan.scan_run([f], [])] == ["member_id"]


def test_json_key_still_labels_its_value():
    """Decoding JSON must not lose a label that lives in the key (unknown DOB under a DOB key)."""
    assert _kinds(json.dumps({"DOB": "03/04/1980"})) == {"dob"}
    assert _kinds(json.dumps({"x": [{"Date of Birth": "1980-03-04"}]})) == {"dob"}


def test_genuine_redacted_thinking_data_not_scanned():
    blob = "EmwKAhgBEgy3va3pzix/M123456+YWJjZGVmZ2hpams=="
    line = json.dumps({"content": [{"type": "redacted_thinking", "data": blob}]})
    assert phi_scan.scan_run([], [line]) == []
    assert phi_scan.scan_run([], [json.dumps({"type": "redacted_thinking", "data": blob}, indent=2)]) == []


def test_data_key_outside_redacted_thinking_is_scanned():
    assert _kinds(json.dumps({"data": "abc/M999999+def"})) == {"member_id"}
    assert _kinds(json.dumps({"type": "thinking", "data": "abc/M999999+defghijklmn"})) == {"member_id"}
    assert _kinds(json.dumps({"type": "redacted_thinking", "data": CANARY["name"]})) == {"name"}
    assert _kinds('x\n  "data": "M999999"\n') == {"member_id"}
