"""Outbound-prompt guard (PLAN section 3.3; owner SWE-A).

WP-0 contract body. A's final version: RedactionError -> LLMError("redaction failed; request not sent"),
and opens span llm.{purpose}. This is the ONLY place the outbound prompt is redacted, so every client
built anywhere must be wrapped in RedactingClient.
"""

from __future__ import annotations

from remitwatch import redact
from remitwatch.llm.types import LLMClient, LLMRequest, LLMResponse


class PromptLog:
    """Records what actually left the process (already redacted)."""

    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    def texts(self) -> list[str]:
        return [r.model_dump_json() for r in self.requests]


class RedactingClient:
    def __init__(self, inner: LLMClient, log: PromptLog | None = None) -> None:
        self._inner = inner
        self._log = log

    def complete(self, request: LLMRequest) -> LLMResponse:
        safe = redact.redact_request(request)
        if self._log is not None:
            self._log.requests.append(safe)
        return self._inner.complete(safe)
