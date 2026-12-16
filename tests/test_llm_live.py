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


def test_env_alone_is_not_enough(monkeypatch):
    # #7: the env var plus a TTY "y" are both required on every no-client path (ClaudeReader, run_accuracy).
    made, prompts = [], []
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda: made.append(1) or "sdk"))
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(LiveNotApproved, match="interactive"):
        AnthropicClient()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda p: prompts.append(p) or "n")
    with pytest.raises(LiveNotApproved, match="not confirmed"):
        AnthropicClient()
    assert made == []
    monkeypatch.setattr("builtins.input", lambda p: prompts.append(p) or "y")
    AnthropicClient()
    AnthropicClient()  # confirmed once per process
    assert made == [1, 1] and len(prompts) == 2


def test_confirm_requires_env_tty_and_yes(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda p: "y")
    assert "EVAL_LIVE_APPROVED" in live.confirm("q? ")  # env missing -> refusal reason
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    assert live.confirm("q? ") is None and live.confirmed() is True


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
    from remitwatch.llm.types import ThinkingBlock

    assert resp.content == [ThinkingBlock(thinking="", signature=""), TextBlock(text='{"claims": []}')]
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
    assert call["betas"] == ["server-side-fallback-2026-07-01"]
    assert resp.stop_reason == "tool_use"
    assert resp.content[1] == ToolUseBlock(id="tu1", name="lookup_reason_code", input={"code": "197"})
    assert resp.usage.input_tokens == 100 and resp.usage.output_tokens == 20


def test_sdk_errors_become_llm_error():
    with pytest.raises(LLMError, match="boom"):
        AnthropicClient(fake_sdk(FakeSDKMessages(error=RuntimeError("boom")))).complete(_extract_req())
    with pytest.raises(LLMError) as info:  # SDK error text may quote the request: capped
        AnthropicClient(fake_sdk(FakeSDKMessages(error=RuntimeError("x" * 5000)))).complete(_extract_req())
    assert len(str(info.value)) <= 240
    with pytest.raises(LLMError, match="pause_turn"):
        AnthropicClient(fake_sdk(FakeSDKMessages(stop_reason="pause_turn"))).complete(_extract_req())


def test_module_does_not_import_anthropic():
    assert "import anthropic" not in open(live.__file__).read().split("def __init__")[0]


def _explain_req(**over):
    base = dict(purpose="explain", case_id="CLM-0003#L1#CO-197", model="claude-opus-5-5", system="sys",
                max_tokens=4096, tools=[ToolSpec(name="lookup_reason_code", description="d", input_schema={})],
                messages=[Message(role="user", content=[TextBlock(text="explain")])])
    return LLMRequest(**{**base, **over})


def test_tool_use_mapping_keeps_thinking():
    from remitwatch.llm.types import ThinkingBlock

    msgs = FakeSDKMessages(stop_reason="tool_use", blocks=[
        SimpleNamespace(type="thinking", thinking="", signature="sig-abc"),
        SimpleNamespace(type="tool_use", id="tu1", name="lookup_reason_code", input={"code": "197"})])
    client = AnthropicClient(fake_sdk(msgs))
    resp = client.complete(_explain_req())
    assert resp.content[0] == ThinkingBlock(thinking="", signature="sig-abc")
    # replayed assistant turn carries the thinking block back byte-for-byte
    follow = _explain_req(messages=[
        Message(role="user", content=[TextBlock(text="explain")]),
        Message(role="assistant", content=resp.content),
        Message(role="user", content=[ToolResultBlock(tool_use_id="tu1", content="{}")])])
    client.complete(follow)
    sent = msgs.calls[-1]["messages"][1]["content"]
    assert sent[0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    assert sent[1]["type"] == "tool_use"


def test_explain_sends_fallbacks_effort_and_request_cap():
    msgs = FakeSDKMessages()
    AnthropicClient(fake_sdk(msgs)).complete(_explain_req())
    (call,) = msgs.calls
    assert call["betas"] == ["server-side-fallback-2026-07-01"] and call["fallbacks"] == "default"
    assert call["max_tokens"] == 4096 and call["output_config"] == {"effort": "low"}
    assert "thinking" not in call


def test_explain_refusal_is_a_clean_response():
    msgs = FakeSDKMessages(stop_reason="refusal", blocks=[
        SimpleNamespace(type="fallback", **{"from_": None, "to": None}),
        SimpleNamespace(type="redacted_thinking", data="x")])
    resp = AnthropicClient(fake_sdk(msgs)).complete(_explain_req())
    from remitwatch.llm.types import RedactedThinkingBlock

    assert resp.stop_reason == "refusal" and resp.content == [RedactedThinkingBlock(data="x")]


def test_types_thinking_block_in_union():
    from remitwatch.llm.types import ThinkingBlock

    m = Message(role="assistant", content=[{"type": "thinking", "signature": "s"}])
    assert m.content[0] == ThinkingBlock(thinking="", signature="s")


def test_redacted_thinking_kept_and_sent_back_unchanged():
    from remitwatch.llm.types import RedactedThinkingBlock

    msgs = FakeSDKMessages(stop_reason="tool_use", blocks=[
        SimpleNamespace(type="redacted_thinking", data="opaque=="),
        SimpleNamespace(type="tool_use", id="tu1", name="lookup_reason_code", input={"code": "197"})])
    client = AnthropicClient(fake_sdk(msgs))
    resp = client.complete(_explain_req())
    assert resp.content[0] == RedactedThinkingBlock(data="opaque==")
    client.complete(_explain_req(messages=[
        Message(role="user", content=[TextBlock(text="explain")]),
        Message(role="assistant", content=resp.content),
        Message(role="user", content=[ToolResultBlock(tool_use_id="tu1", content="{}")])]))
    assert msgs.calls[-1]["messages"][1]["content"][0] == {"type": "redacted_thinking", "data": "opaque=="}
    m = Message(role="assistant", content=[{"type": "redacted_thinking", "data": "d"}])
    assert m.content[0] == RedactedThinkingBlock(data="d")
