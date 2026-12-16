"""LLM client seam types (PLAN section 3.1). Frozen at T0: change only with EM sign-off.

Amended (DECISIONS.md, Elena + Derrick rulings): ThinkingBlock carries the provider's thinking blocks so
replayed assistant turns send them back unchanged; RedactedThinkingBlock does the same for opaque ones.
The outbound redactor passes both through untouched.

case_id: extraction = claim id ("CLM-0001"); explainer = f"{claim_id}#L{line_number}#{group_code}-{carc}".
"""

from __future__ import annotations

from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

Purpose = Literal["extract", "explain"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Usage(_Strict):
    input_tokens: int = 0
    output_tokens: int = 0


class ToolSpec(_Strict):
    name: str
    description: str
    input_schema: dict


class TextBlock(_Strict):
    type: Literal["text"] = "text"
    text: str


class ThinkingBlock(_Strict):
    type: Literal["thinking"] = "thinking"
    thinking: str = ""
    signature: str


class RedactedThinkingBlock(_Strict):
    """Opaque provider thinking; sent back unchanged like ThinkingBlock."""
    type: Literal["redacted_thinking"] = "redacted_thinking"
    data: str


class ToolUseBlock(_Strict):
    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict


class ToolResultBlock(_Strict):
    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str
    content: str
    is_error: bool = False


Block = Annotated[TextBlock | ThinkingBlock | RedactedThinkingBlock | ToolUseBlock | ToolResultBlock,
                  Field(discriminator="type")]


class Message(_Strict):
    role: Literal["user", "assistant"]
    content: list[Block]


class LLMRequest(_Strict):
    purpose: Purpose
    case_id: str
    model: str
    system: str
    messages: list[Message]
    tools: list[ToolSpec] = []
    output_schema: dict | None = None
    max_tokens: int
    effort: str = "low"
    step: int = 0


class LLMResponse(_Strict):
    content: list[Block]
    stop_reason: Literal["end_turn", "tool_use", "max_tokens", "refusal"]
    model: str
    usage: Usage


class LLMError(Exception):
    """The only exception an LLMClient may raise."""


class LLMClient(Protocol):
    def complete(self, request: LLMRequest) -> LLMResponse:  # raises LLMError only
        ...
