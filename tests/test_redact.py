"""P1-1 / PLAN 3.2-3.3: the redactor and the outbound-prompt guard."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from phi_fixtures import CANARY, CapturingClient, all_pages, canary_text, canary_values, page, request
from remitwatch import redact
from remitwatch.llm import guard
from remitwatch.llm.types import (
    LLMError,
    LLMRequest,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
)


def _line(text: str, n: int) -> str:
    return text.splitlines()[n - 1]


def test_clm0001_name_line():
    out = redact.redact_text(page("CLM-0001"))
    assert _line(out, 8) == "NAME [NAME]  MID [MEMBER_ID]  ACNT CLM-0001  ICN PCN0001445926  ASG Y"


def test_layout2_layout3_patient_lines():
    assert _line(redact.redact_text(page("CLM-0004")), 5) == "Patient: [NAME]    Member: [MEMBER_ID]"
    assert _line(redact.redact_text(page("CLM-0005")), 7) == "Patient: [NAME]     Member ID: [MEMBER_ID]"


def test_keeps_business_values():
    for cid in ("CLM-0001", "CLM-0004", "CLM-0005"):
        src = page(cid)
        out = redact.redact_text(src)
        changed = [(a, b) for a, b in zip(src.splitlines(), out.splitlines()) if a != b]
        assert len(changed) == 1, (cid, changed)  # only the patient line changes
    out1 = redact.redact_text(page("CLM-0001"))
    for keep in ("CLM-0001", "PCN0001445926", "99213", "CO-45", "PR-3", "150.00", "92.00", "67.00",
                 "1018 101825", "0000000103", "SYN RIVERSIDE FAMILY MEDICINE", "120 MAIN ST",
                 "PO BOX 4400", "1-800-555-0140", "REMIT DATE 11/03/2025"):
        assert keep in out1, keep
    out5 = redact.redact_text(page("CLM-0005"))
    for keep in ("2200 Harbor Way", "1-800-555-0190", "21-Jun-2025", "MA01", "PCN0005373168", "CO 45"):
        assert keep in out5, keep
    assert redact.redact_text("PT-001 claim CLM-0019 CO-97 M80 N290 $1,450.00") == (
        "PT-001 claim CLM-0019 CO-97 M80 N290 $1,450.00"
    )


def test_redacts_each_class_and_canary():
    out = redact.redact_text(canary_text())
    for value in canary_values():
        assert value not in out, value
    for placeholder in redact.PLACEHOLDERS.values():
        assert placeholder in out, placeholder
    assert redact.redact_text("call (217) 555-0100 or 217.555.0100") == "call [PHONE] or [PHONE]"
    assert redact.redact_text("Date of Birth: 09/09/1999  Sex: M") == "Date of Birth: [DOB]  Sex: M"


def test_line_count_preserved_all_50_pages():
    pages = all_pages()
    assert len(pages) == 50
    for cid, src in pages.items():
        out = redact.redact_text(src)
        assert out.count("\n") == src.count("\n"), cid
        changed = [a for a, b in zip(src.splitlines(), out.splitlines()) if a != b]
        assert changed and all("SYN-" in a for a in changed), (cid, changed)  # only patient lines change
        assert "SYN-" not in out, cid
        assert cid in out, cid


def test_idempotent():
    for src in [*all_pages().values(), canary_text()]:
        once = redact.redact_text(src)
        assert redact.redact_text(once) == once


class _Rec(BaseModel):
    claim_id: str
    name: str
    note: str


def test_redact_obj_keys():
    obj = {
        "claim_id": "CLM-0001",
        "patient_name": "Plain Person",  # no pattern would catch this: the key does
        "Member_ID": "X-1",
        "dob": "1999-09-09",
        "lines": [{"address": "anywhere", "cpt": "99213"}],
        "pair": ("SYN-Canary Testpatient", 3),
        "rec": _Rec(claim_id="CLM-0002", name="Plain Person", note=f"called {CANARY['phone']}"),
        "n": 5,
        "none": None,
    }
    out = redact.redact_obj(obj)
    assert out["claim_id"] == "CLM-0001"
    assert out["patient_name"] == "[NAME]"
    assert out["Member_ID"] == "[MEMBER_ID]"
    assert out["dob"] == "[DOB]"
    assert out["lines"] == [{"address": "[ADDRESS]", "cpt": "99213"}]
    assert out["pair"] == ("[NAME]", 3)
    assert isinstance(out["rec"], _Rec)
    assert out["rec"].name == "[NAME]" and out["rec"].note == "called [PHONE]"
    assert out["rec"].claim_id == "CLM-0002"
    assert out["n"] == 5 and out["none"] is None
    assert obj["patient_name"] == "Plain Person"  # input not mutated


def test_redaction_error_is_fail_closed(monkeypatch):
    def boom(text):
        raise RuntimeError("bug")

    monkeypatch.setattr(redact, "_redact_line", boom)
    with pytest.raises(redact.RedactionError):
        redact.redact_text("anything")
    with pytest.raises(redact.RedactionError):
        redact.redact_obj({"a": "b"})


def _full_request() -> LLMRequest:
    return LLMRequest(
        purpose="explain", case_id="CLM-0001#L1#CO-45", model="m",
        system=f"system mentions {CANARY['name']}",
        messages=[
            Message(role="user", content=[TextBlock(text=page("CLM-0001"))]),
            Message(role="assistant", content=[
                ToolUseBlock(id="t1", name="get_claim_context",
                             input={"claim_id": "CLM-0001", "name": CANARY["name"], "q": CANARY["phone"]}),
            ]),
            Message(role="user", content=[
                ToolResultBlock(tool_use_id="t1", content=f'{{"member": "{CANARY["member_id"]}"}}'),
            ]),
        ],
        max_tokens=10,
    )


def test_redact_request_all_text_blocks():
    req = _full_request()
    safe = redact.redact_request(req)
    dumped = safe.model_dump_json()
    for value in [*canary_values(), "SYN-FISCHER", "M000001"]:
        assert value not in dumped, value
    assert "CLM-0001" in dumped and "PCN0001445926" in dumped
    assert safe.messages[1].content[0].input["claim_id"] == "CLM-0001"
    assert req.system.endswith(CANARY["name"])  # original untouched


def test_guard_redacts_and_logs():
    inner, log = CapturingClient(), guard.PromptLog()
    client = guard.RedactingClient(inner, log)
    resp = client.complete(request(page("CLM-0001")))
    assert resp.stop_reason == "end_turn"
    sent = inner.calls[0].model_dump_json()
    assert "SYN-FISCHER" not in sent and "[NAME]" in sent
    assert log.texts() == [inner.calls[0].model_dump_json()]


def test_guard_fail_closed(monkeypatch):
    def boom(text):
        raise RuntimeError("redactor bug")

    monkeypatch.setattr(redact, "redact_text", boom)
    inner, log = CapturingClient(), guard.PromptLog()
    with pytest.raises(LLMError, match="redaction failed; request not sent"):
        guard.RedactingClient(inner, log).complete(request(page("CLM-0001")))
    assert inner.calls == []
    assert log.requests == []


def test_python_repr_and_patient_prefixed_keys():
    """Found by the #8 eval: a logged dict repr kept a bare DOB and lost a closing quote."""
    rec = {"claim_id": "CLM-0001", "patient_name": CANARY["name"], "patient_dob": CANARY["dob"],
           "member_id": CANARY["member_id"]}
    out = redact.redact_text(repr(rec))
    assert out == ("{'claim_id': 'CLM-0001', 'patient_name': '[NAME]', 'patient_dob': '[DOB]', "
                   "'member_id': '[MEMBER_ID]'}")
    assert redact.redact_text('{"patient_phone": "x-y"}') == '{"patient_phone": "[PHONE]"}'
    assert redact.redact_text("{'payer_name': 'NORTHWIND HEALTH'}") == "{'payer_name': 'NORTHWIND HEALTH'}"
    assert redact.redact_obj({"patient_dob": "1999-09-09"}) == {"patient_dob": "[DOB]"}
    assert redact.is_phi_key("Patient_Member_ID") and not redact.is_phi_key("payer_name")


# ---------- review fixes (Chloe's NITs promoted by the Delivery Lead) ----------

PROSE_UNCHANGED = [
    "Resubmit line 1 Office visit the right way",
    "Resubmit line 2 Vitamin D test with the right code, that way",
    "Member: eligibility ended before 08/14/2025, so CO-27 applies.",
    "Patient: responsibility is $0.00 because CO-197 applies to line 1.",
    "Member ID: not on file, so CO-16 with N290 applies.",
    "DOB: not needed for this denial; CO-97 with M80 applies.",
]


@pytest.mark.parametrize("text", PROSE_UNCHANGED)
def test_billing_prose_is_not_redacted(text):
    from remitwatch import phi_scan

    assert redact.redact_text(text) == text
    assert phi_scan.scan_run([], [text]) == []


def test_address_needs_address_shape():
    assert redact.redact_text("lives at 500 Oak St today") == "lives at [ADDRESS] today"
    assert redact.redact_text("742 EVERGREEN TERRACE, SPRINGFIELD") == "[ADDRESS], SPRINGFIELD"
    assert redact.redact_text(f"Address: {CANARY['address']}") == "Address: [ADDRESS]"
    assert redact.redact_text("12 North Maple Ave") == "[ADDRESS]"


def test_labels_take_only_identifier_shaped_values():
    assert redact.redact_text("Member: M123456, eligibility ended") == "Member: [MEMBER_ID], eligibility ended"
    assert redact.redact_text("Member ID: XK-2041 was termed") == "Member ID: [MEMBER_ID] was termed"
    assert redact.redact_text("Patient: Jane Doe because CO-197") == "Patient: [NAME] because CO-197"
    assert redact.redact_text("Patient Name: Doe, Jane was seen") == "Patient Name: [NAME] was seen"
    assert redact.redact_text("DOB 09/09/1999 and Sex M") == "DOB [DOB] and Sex M"
    assert redact.redact_text("Birth Date: Sep 9, 1999.") == "Birth Date: [DOB]."
    assert redact.redact_text("NAME SYN-FISCHER, MORGAN  MID M000001  ACNT CLM-0001") == (
        "NAME [NAME]  MID [MEMBER_ID]  ACNT CLM-0001")


def test_protocol_name_fields_are_not_phi():
    from remitwatch.llm.types import LLMResponse, ToolSpec, Usage

    resp = LLMResponse(content=[ToolUseBlock(id="t1", name="get_claim_context",
                                             input={"claim_id": "CLM-0001", "name": "Plain Person"})],
                       stop_reason="tool_use", model="m", usage=Usage())
    out = redact.redact_obj(resp)
    assert out.content[0].name == "get_claim_context"
    assert out.content[0].input == {"claim_id": "CLM-0001", "name": "[NAME]"}  # data dict: still PHI
    spec = ToolSpec(name="lookup_reason_code", description="d", input_schema={"type": "object"})
    assert redact.redact_obj(spec).name == "lookup_reason_code"
    dumped = _full_request().model_dump(mode="json")
    dumped["tools"] = [{"name": "get_claim_context", "description": "d", "input_schema": {}}]
    out = redact.redact_obj(dumped)
    assert out["tools"][0]["name"] == "get_claim_context"
    assert out["messages"][1]["content"][0]["name"] == "get_claim_context"
    assert out["messages"][1]["content"][0]["input"]["name"] == "[NAME]"
    # JSON text: a tool name under "name" stays, a person's name goes
    assert redact.redact_text('{"type": "tool_use", "name": "get_claim_context"}') == (
        '{"type": "tool_use", "name": "get_claim_context"}')
    assert redact.redact_text('{"name": "Plain Person"}') == '{"name": "[NAME]"}'
    # unambiguous PHI keys are redacted in every context
    assert redact.redact_obj({"type": "x", "patient_name": "Plain Person", "dob": "1999-09-09"}) == {
        "type": "x", "patient_name": "[NAME]", "dob": "[DOB]"}


def test_values_after_escaped_newline_in_repr():
    """Labels now stop at the identifier, so values after a literal \\n in a repr must match on their own."""
    values = [CANARY["name"], f"DOB: {CANARY['dob']}", CANARY["member_id"], CANARY["address"], CANARY["phone"]]
    out = redact.redact_text(repr({"note": "x\n" + "\n".join(values)}))
    for value in canary_values():  # a bare unlabelled DOB is out of scope by design (label/key only)
        assert value not in out, value


def test_name_exemption_only_for_exact_protocol_shapes():
    """Review r2: a `type`/`description`/`input` key alone must not turn off bare-`name` redaction."""
    assert redact.redact_obj({"type": "patient", "name": "skyler lin"}) == {"type": "patient", "name": "[NAME]"}
    assert redact.redact_obj({"description": "follow-up visit", "name": "Jane Doe"}) == {
        "description": "follow-up visit", "name": "[NAME]"}
    assert redact.redact_obj({"input": {"x": 1}, "name": "Jane Doe"})["name"] == "[NAME]"
    assert redact.redact_obj({"type": "tool_use", "name": "Jane Doe"})["name"] == "[NAME]"  # no id/input
    # exact protocol shapes keep their tool names
    spec = {"name": "get_claim_context", "description": "d", "input_schema": {"type": "object"}}
    assert redact.redact_obj(spec)["name"] == "get_claim_context"
    use = {"type": "tool_use", "id": "t1", "name": "lookup_reason_code", "input": {"name": "Jane Doe"}}
    assert redact.redact_obj(use) == {"type": "tool_use", "id": "t1", "name": "lookup_reason_code",
                                      "input": {"name": "[NAME]"}}


# ---------- I3: thinking blocks (DECISIONS: Elena's carry-through ruling + Derrick's pass-through ruling) ----------

def _thinking_cls():
    """B's llm.types.ThinkingBlock once it lands; until then a stand-in with the ruled shape."""
    from typing import Literal

    from remitwatch.llm import types

    if hasattr(types, "ThinkingBlock"):
        return types.ThinkingBlock

    class ThinkingBlock(BaseModel):
        type: Literal["thinking"] = "thinking"
        thinking: str = ""
        signature: str

    return ThinkingBlock


def _thinking():
    return _thinking_cls()(thinking=f"The patient {CANARY['name']} ({CANARY['member_id']}) needs CO-197 context.",
                           signature="EqQBCkYIBxgCKkBzaWduYXR1cmUrL3ZhbHVlPT0M123456AbCdEf==")


def _request_with(blocks) -> LLMRequest:
    msg = Message.model_construct(role="assistant", content=blocks)  # model_construct: Block union may predate it
    return LLMRequest.model_construct(**{**request("x").model_dump(), "messages": [
        Message(role="user", content=[TextBlock(text=f"hi {CANARY['name']}")]), msg]})


def test_redact_request_passes_thinking_unchanged():
    think = _thinking()
    before = think.model_dump_json()
    use = ToolUseBlock(id="t1", name="get_claim_context", input={"claim_id": "CLM-0003"})
    safe = redact.redact_request(_request_with([think, use]))
    out = safe.messages[1].content[0]
    assert out.model_dump_json() == before  # byte-for-byte: the signature must still verify
    assert out.thinking == think.thinking and out.signature == think.signature
    assert safe.messages[0].content[0].text == "hi [NAME]"  # everything else is still redacted
    assert safe.messages[1].content[1].name == "get_claim_context"


def test_guard_sends_thinking_unchanged():
    think = _thinking()
    inner = CapturingClient()
    guard.RedactingClient(inner, guard.PromptLog()).complete(_request_with([think]))
    assert inner.calls[0].messages[1].content[0].model_dump_json() == think.model_dump_json()


def test_thinking_text_redacted_on_trace_and_log_paths():
    think = _thinking()
    out = redact.redact_obj(think)
    assert CANARY["name"] not in out.thinking and "[NAME]" in out.thinking and "[MEMBER_ID]" in out.thinking
    assert CANARY["name"] not in redact.redact_text(think.model_dump_json())


def test_unsigned_thinking_block_is_redacted():
    """Review r4 NIT: provider thinking is always signed; an unsigned block is not genuine, so redact it."""
    unsigned = _thinking_cls()(thinking=f"about {CANARY['name']}", signature="")
    out = redact.redact_request(_request_with([unsigned])).messages[1].content[0]
    assert out.thinking == "about [NAME]" and out.signature == ""


# ---------- redacted_thinking blocks (Derrick: Ben adds RedactedThinkingBlock(type="redacted_thinking", data)) ----------

def _redacted_thinking_cls():
    from typing import Literal

    from remitwatch.llm import types

    if hasattr(types, "RedactedThinkingBlock"):
        return types.RedactedThinkingBlock

    class RedactedThinkingBlock(BaseModel):
        type: Literal["redacted_thinking"] = "redacted_thinking"
        data: str

    return RedactedThinkingBlock


RT_DATA = "EmwKAhgBEgy3va3pzix/M123456+YWJjZGVmZ2hpams=="  # base64; "/M123456+" would hit the member-id pattern


def test_redact_request_passes_redacted_thinking_unchanged():
    block = _redacted_thinking_cls()(data=RT_DATA)
    before = block.model_dump_json()
    safe = redact.redact_request(_request_with([block]))
    assert safe.messages[1].content[0].model_dump_json() == before
    assert safe.messages[0].content[0].text == "hi [NAME]"
    inner = CapturingClient()
    guard.RedactingClient(inner).complete(_request_with([block]))
    assert inner.calls[0].messages[1].content[0].model_dump_json() == before


def test_non_opaque_redacted_thinking_is_redacted():
    """Only a non-empty, no-space opaque blob is genuine; anything else is treated as text."""
    cls = _redacted_thinking_cls()
    out = redact.redact_request(_request_with([cls(data=f"about {CANARY['name']}")])).messages[1].content[0]
    assert out.data == "about [NAME]"
    assert redact.redact_request(_request_with([cls(data="")])).messages[1].content[0].data == ""
