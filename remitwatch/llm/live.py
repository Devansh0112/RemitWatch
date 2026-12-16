"""Live Anthropic client (PLAN 3.1). Gated: never constructed without approval.

Without an injected SDK client it refuses (LiveNotApproved) unless BOTH gates hold: EVAL_LIVE_APPROVED
equals today's ISO date, AND a person answered "y" at an interactive prompt in this process (confirm()).
Only then is `anthropic` imported. scripts/run_eval.py asks once (after printing the cost ceiling); any
other entry point (ClaudeReader, run_accuracy --reader claude) is asked here. Tests inject a fake SDK client.
"""

from __future__ import annotations

import os
import sys
from datetime import date

from remitwatch.llm.types import (
    LLMError,
    LLMRequest,
    LLMResponse,
    Message,
    RedactedThinkingBlock,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)

APPROVAL_ENV = "EVAL_LIVE_APPROVED"
_STOPS = ("end_turn", "tool_use", "max_tokens", "refusal")
_ERROR_TEXT_CAP = 200  # SDK error text can quote request content
_confirmed = False


class LiveNotApproved(LLMError):
    """A live call was attempted without today's approval."""


def live_approved() -> bool:
    return os.environ.get(APPROVAL_ENV) == date.today().isoformat()


def confirmed() -> bool:
    return _confirmed


def confirm(question: str) -> str | None:
    """Ask once per process. Returns None when live calls are allowed, else the refusal reason."""
    global _confirmed
    if not live_approved():
        return f"{APPROVAL_ENV} must equal today's date ({date.today().isoformat()})"
    if _confirmed:
        return None
    if not sys.stdin.isatty():
        return "needs an interactive terminal to confirm"
    if input(question).strip().lower() != "y":
        return "not confirmed"
    _confirmed = True
    return None


def _block(b) -> dict:
    if isinstance(b, TextBlock):
        return {"type": "text", "text": b.text}
    if isinstance(b, ToolUseBlock):
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if isinstance(b, ThinkingBlock):  # sent back unchanged (the provider checks the signature)
        return {"type": "thinking", "thinking": b.thinking, "signature": b.signature}
    if isinstance(b, RedactedThinkingBlock):
        return {"type": "redacted_thinking", "data": b.data}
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
            reason = confirm("Make live model calls (cost not estimated for this entry point)? [y/N] ")
            if reason is not None:
                raise LiveNotApproved(f"live model calls refused: {reason}")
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
        # explain: same refusal fallback as extraction (a classifier refusal on one denial would otherwise
        # end that denial as model_error). No `thinking` field: the model runs adaptive; effort is the control.
        kwargs = dict(
            model=request.model,
            max_tokens=request.max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=request.system,
            messages=[_message(m, plain=False) for m in request.messages],
            output_config={"effort": request.effort},
        )
        if request.tools:
            kwargs["tools"] = [t.model_dump() for t in request.tools]
        return self._client.beta.messages, kwargs

    def complete(self, request: LLMRequest) -> LLMResponse:
        resource, kwargs = self._kwargs(request)
        try:
            response = resource.create(**kwargs)
        except Exception as exc:  # SDK errors (and anything else) leave as LLMError only
            raise LLMError(f"{type(exc).__name__}: {str(exc)[:_ERROR_TEXT_CAP]}") from exc
        if response.stop_reason not in _STOPS:
            raise LLMError(f"unsupported stop_reason {response.stop_reason!r}")
        try:
            content = []
            for b in response.content:
                if b.type == "text":
                    content.append(TextBlock(text=b.text))
                elif b.type == "tool_use":
                    content.append(ToolUseBlock(id=b.id, name=b.name, input=dict(b.input)))
                elif b.type == "thinking":
                    content.append(ThinkingBlock(thinking=getattr(b, "thinking", "") or "",
                                                 signature=getattr(b, "signature", "") or ""))
                elif b.type == "redacted_thinking":
                    content.append(RedactedThinkingBlock(data=getattr(b, "data", "") or ""))
                # other block types (fallback switch points) are not replayed
            raw_usage = getattr(response, "usage", None)
            usage = Usage(input_tokens=getattr(raw_usage, "input_tokens", 0) or 0,
                          output_tokens=getattr(raw_usage, "output_tokens", 0) or 0)
            return LLMResponse(content=content, stop_reason=response.stop_reason, model=response.model,
                               usage=usage)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"could not map the SDK response: {type(exc).__name__}: {exc}") from exc
