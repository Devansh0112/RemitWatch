import sys
from datetime import date
from types import SimpleNamespace

import pytest

from remitwatch.extractor.readers import SYSTEM_PROMPT
from remitwatch.extractor.reply import reply_schema
from remitwatch.llm import live
from remitwatch.llm.live import AnthropicClient, LiveNotApproved
from remitwatch.llm.types import LLMError, LLMRequest, Message, TextBlock, ToolResultBlock, ToolSpec, ToolUseBlock
from tests.eval_fixtures import FakeSDKMessages, fake_sdk


def _extract_req():
    return LLMRequest(purpose="extract", case_id="CLM-0001", model="claude-opus-5-5", system=SYSTEM_PROMPT,
                      messages=[Message(role="user", content=[TextBlock(text="<remittance>\nL01  hi\n</remittance>")])],
                      output_schema=reply_schema(), max_tokens=16000)


def test_refuses_without_approval_env(monkeypatch):
    called = []
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda: called.append(1)))
    with pytest.raises(LiveNotApproved):
        AnthropicClient()
    monkeypatch.setenv("EVAL_LIVE_APPROVED", "1999-01-01")  # stale approval is not approval
    with pytest.raises(LiveNotApproved):
        AnthropicClient()
    assert called == []
    assert issubclass(LiveNotApproved, LLMError)


def test_approved_env_builds_sdk_client(monkeypatch):
    made = []
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda: made.append(1) or "sdk"))
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    AnthropicClient()
    assert made == [1]


def test_extract_kwargs_match_legacy():
    msgs = FakeSDKMessages(blocks=[SimpleNamespace(type="thinking", thinking=""),
                                   SimpleNamespace(type="text", text='{"claims": []}')])
    resp = AnthropicClient(fake_sdk(FakeSDKMessages(), beta=msgs)).complete(_extract_req())
    (call,) = msgs.calls
    assert call == {
        "model": "claude-opus-5-5",
        "max_tokens": 16000,
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": reply_schema()}},
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": "<remittance>\nL01  hi\n</remittance>"}],
    }
    assert resp.content == [TextBlock(text='{"claims": []}')]
    assert (resp.usage.input_tokens, resp.usage.output_tokens) == (11, 7)


def test_tool_use_mapping():
    msgs = FakeSDKMessages(stop_reason="tool_use", usage=(100, 20), blocks=[
        SimpleNamespace(type="text", text="looking"),
        SimpleNamespace(type="tool_use", id="tu1", name="lookup_reason_code", input={"code": "197"})])
    req = LLMRequest(
        purpose="explain", case_id="CLM-0003#L1#CO-197", model="claude-opus-5-5", system="sys", max_tokens=1024,
        tools=[ToolSpec(name="lookup_reason_code", description="d", input_schema={"type": "object"})],
        messages=[Message(role="user", content=[TextBlock(text="explain")]),
                  Message(role="assistant", content=[ToolUseBlock(id="t0", name="get_claim_context", input={"claim_id": "CLM-0003"})]),
                  Message(role="user", content=[ToolResultBlock(tool_use_id="t0", content="{}")])])
    resp = AnthropicClient(fake_sdk(msgs)).complete(req)
    (call,) = msgs.calls
    assert call["output_config"] == {"effort": "low"}
    assert call["tools"] == [{"name": "lookup_reason_code", "description": "d", "input_schema": {"type": "object"}}]
    assert call["messages"][0] == {"role": "user", "content": [{"type": "text", "text": "explain"}]}
    assert call["messages"][2]["content"][0] == {"type": "tool_result", "tool_use_id": "t0", "content": "{}",
                                                 "is_error": False}
    assert "betas" not in call
    assert resp.stop_reason == "tool_use"
    assert resp.content[1] == ToolUseBlock(id="tu1", name="lookup_reason_code", input={"code": "197"})
    assert resp.usage.input_tokens == 100 and resp.usage.output_tokens == 20


def test_sdk_errors_become_llm_error():
    with pytest.raises(LLMError, match="boom"):
        AnthropicClient(fake_sdk(FakeSDKMessages(error=RuntimeError("boom")))).complete(_extract_req())
    with pytest.raises(LLMError, match="pause_turn"):
        AnthropicClient(fake_sdk(FakeSDKMessages(stop_reason="pause_turn"))).complete(_extract_req())


def test_module_does_not_import_anthropic():
    assert "import anthropic" not in open(live.__file__).read().split("def __init__")[0]
