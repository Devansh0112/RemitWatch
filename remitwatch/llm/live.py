"""Live Anthropic client (PLAN 3.1). Gated: never constructed without approval.

Without an injected SDK client it refuses (LiveNotApproved) unless EVAL_LIVE_APPROVED equals
today's ISO date; only then is `anthropic` imported. Tests always inject a fake SDK client.
"""

from __future__ import annotations

import os
from datetime import date

from remitwatch.llm.types import (
    LLMError,
    LLMRequest,
    LLMResponse,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)

APPROVAL_ENV = "EVAL_LIVE_APPROVED"
_STOPS = ("end_turn", "tool_use", "max_tokens", "refusal")


class LiveNotApproved(LLMError):
    """A live call was attempted without today's approval."""


def live_approved() -> bool:
    return os.environ.get(APPROVAL_ENV) == date.today().isoformat()


def _block(b) -> dict:
    if isinstance(b, TextBlock):
        return {"type": "text", "text": b.text}
    if isinstance(b, ToolUseBlock):
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if isinstance(b, ToolResultBlock):
        return {"type": "tool_result", "tool_use_id": b.tool_use_id, "content": b.content, "is_error": b.is_error}
    raise LLMError(f"unknown block {type(b).__name__}")


def _message(m: Message, *, plain: bool) -> dict:
    if plain and len(m.content) == 1 and isinstance(m.content[0], TextBlock):
        return {"role": m.role, "content": m.content[0].text}  # legacy ClaudeReader shape
    return {"role": m.role, "content": [_block(b) for b in m.content]}


class AnthropicClient:
    def __init__(self, client=None) -> None:
        if client is None:
            if not live_approved():
                raise LiveNotApproved(f"live model calls need {APPROVAL_ENV}={date.today().isoformat()}")
            import anthropic

            client = anthropic.Anthropic()
        self._client = client

    def _kwargs(self, request: LLMRequest) -> tuple[object, dict]:
        if request.purpose == "extract":
            output_config: dict = {"effort": request.effort}
            if request.output_schema is not None:
                output_config["format"] = {"type": "json_schema", "schema": request.output_schema}
            return self._client.beta.messages, dict(
                model=request.model,
                max_tokens=request.max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config=output_config,
                system=request.system,
                messages=[_message(m, plain=True) for m in request.messages],
            )
        kwargs = dict(
            model=request.model,
            max_tokens=request.max_tokens,
            system=request.system,
            messages=[_message(m, plain=False) for m in request.messages],
            output_config={"effort": request.effort},
        )
        if request.tools:
            kwargs["tools"] = [t.model_dump() for t in request.tools]
        return self._client.messages, kwargs

    def complete(self, request: LLMRequest) -> LLMResponse:
        resource, kwargs = self._kwargs(request)
        try:
            response = resource.create(**kwargs)
        except Exception as exc:  # SDK errors (and anything else) leave as LLMError only
            raise LLMError(f"{type(exc).__name__}: {exc}") from exc
        if response.stop_reason not in _STOPS:
            raise LLMError(f"unsupported stop_reason {response.stop_reason!r}")
        try:
            content = []
            for b in response.content:
                if b.type == "text":
                    content.append(TextBlock(text=b.text))
                elif b.type == "tool_use":
                    content.append(ToolUseBlock(id=b.id, name=b.name, input=dict(b.input)))
                # other block types (thinking, fallback) carry nothing the pipeline uses
            raw_usage = getattr(response, "usage", None)
            usage = Usage(input_tokens=getattr(raw_usage, "input_tokens", 0) or 0,
                          output_tokens=getattr(raw_usage, "output_tokens", 0) or 0)
            return LLMResponse(content=content, stop_reason=response.stop_reason, model=response.model,
                               usage=usage)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"could not map the SDK response: {type(exc).__name__}: {exc}") from exc
