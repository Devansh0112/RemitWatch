import pytest

from remitwatch import redact
from remitwatch.extractor.llm_reader import LLMPageReader
from remitwatch.extractor.readers import SYSTEM_PROMPT, ClaudeReader, ReaderError
from remitwatch.extractor.reply import reply_schema
from remitwatch.llm.types import LLMError, ToolUseBlock
from tests.eval_fixtures import FakeClient, FakeSDKMessages, fake_sdk


def test_request_shape():
    client = FakeClient(text='{"claims": []}', model="claude-opus-5-5")
    raw, model = LLMPageReader(client, case_id="CLM-0001").read("L01  hello\n")
    assert (raw, model) == ('{"claims": []}', "claude-opus-5-5")
    (req,) = client.calls
    assert req.purpose == "extract" and req.case_id == "CLM-0001"
    assert req.model == "claude-opus-5-5" and req.effort == "low" and req.max_tokens == 16000
    assert req.system == SYSTEM_PROMPT
    assert req.output_schema == reply_schema()
    assert req.tools == []
    (msg,) = req.messages
    assert msg.role == "user" and msg.content[0].text == "<remittance>\nL01  hello\n</remittance>"


def test_llm_error_is_reader_error():
    with pytest.raises(ReaderError, match="model call failed"):
        LLMPageReader(FakeClient(error=LLMError("boom")), case_id="CLM-0001").read("x\n")


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_refusal_and_max_tokens(stop):
    with pytest.raises(ReaderError, match=stop):
        LLMPageReader(FakeClient(stop_reason=stop), case_id="CLM-0001").read("x\n")


def test_no_text_is_reader_error():
    client = FakeClient(content=[ToolUseBlock(id="t", name="n", input={})], stop_reason="end_turn")
    with pytest.raises(ReaderError, match="no text"):
        LLMPageReader(client, case_id="CLM-0001").read("x\n")


def test_claude_reader_is_redacted(monkeypatch):
    def fake_redact(req):
        return req.model_copy(update={"system": req.system + " [REDACTED-BY-GUARD]"})

    monkeypatch.setattr(redact, "redact_request", fake_redact)
    messages = FakeSDKMessages()
    ClaudeReader(client=fake_sdk(messages)).read("L01  hello\n")
    (call,) = messages.calls
    assert call["system"].endswith("[REDACTED-BY-GUARD]")


def test_claude_reader_without_client_needs_approval(monkeypatch):
    import sys
    from datetime import date

    from remitwatch.llm.live import LiveNotApproved

    with pytest.raises(LiveNotApproved):
        ClaudeReader()
    # an exported approval is not enough: no TTY confirmation, no live call (run_accuracy --reader claude)
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(LiveNotApproved):
        ClaudeReader()
