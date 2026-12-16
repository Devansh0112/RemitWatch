"""Shared fakes for SWE-B's eval-harness tests (no network, no SDK)."""

from __future__ import annotations

from types import SimpleNamespace

from remitwatch.llm.types import LLMError, LLMRequest, LLMResponse, TextBlock, Usage

ROOT_RUN = "data/eobs/runs/claude-opus-5-5"


class FakeClient:
    """LLMClient returning a fixed response (or raising), recording every request."""

    def __init__(self, text: str = '{"claims": []}', stop_reason: str = "end_turn", model: str = "m",
                 usage: Usage | None = None, error: Exception | None = None, content=None):
        self.calls: list[LLMRequest] = []
        self._text, self._stop, self._model = text, stop_reason, model
        self._usage = usage or Usage()
        self._error = error
        self._content = content

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self._error is not None:
            raise self._error
        content = self._content if self._content is not None else [TextBlock(text=self._text)]
        return LLMResponse(content=content, stop_reason=self._stop, model=self._model, usage=self._usage)


class FakeSDKMessages:
    """Stands in for anthropic's messages / beta.messages resource."""

    def __init__(self, blocks=None, stop_reason="end_turn", model="claude-opus-5-5", usage=(11, 7), error=None):
        self.calls: list[dict] = []
        self._blocks = blocks if blocks is not None else [SimpleNamespace(type="text", text="{}")]
        self._stop, self._model, self._usage, self._error = stop_reason, model, usage, error

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return SimpleNamespace(stop_reason=self._stop, model=self._model, content=self._blocks,
                               usage=SimpleNamespace(input_tokens=self._usage[0], output_tokens=self._usage[1]))


def fake_sdk(messages: FakeSDKMessages, beta: FakeSDKMessages | None = None):
    return SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=beta or messages))


__all__ = ["FakeClient", "FakeSDKMessages", "fake_sdk", "LLMError"]
