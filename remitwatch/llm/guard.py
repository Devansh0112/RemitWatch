"""Outbound-prompt guard (PLAN section 3.3; owner SWE-A).

This is the ONLY place the outbound prompt is redacted, so every client built anywhere must be wrapped in
RedactingClient. Fail-closed: if redaction fails the request is not sent (LLMError) and nothing is logged.
Each call runs inside span `llm.{purpose}` with ids, model and token counts only (never prompt text).
"""

from __future__ import annotations

from remitwatch import redact, tracing
from remitwatch.llm.types import LLMClient, LLMError, LLMRequest, LLMResponse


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
        # Lazy: readers imports the LLM seam, so a module-level import here would be a cycle.
        if request.purpose == "extract":
            from remitwatch.extractor.readers import INSTRUCTIONS_VERSION as version
        else:
            from remitwatch.agent.models import EXPLAINER_INSTRUCTIONS_VERSION as version
        claim_id = request.case_id.split("#", 1)[0]
        # No source_sha256 here: the parent extract / agent.step span has the page hash; a hash of the
        # redacted prompt would be a different value.
        with tracing.span(f"llm.{request.purpose}", stage=request.purpose, claim_id=claim_id,
                          instructions_version=version, model=request.model, step=request.step) as sp:
            try:
                safe = redact.redact_request(request)
            except Exception as exc:  # RedactionError or anything else: never send unredacted
                raise LLMError("redaction failed; request not sent") from exc
            if self._log is not None:
                self._log.requests.append(safe)
            response = self._inner.complete(safe)
            sp.set(input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens,
                   stop_reason=response.stop_reason)
            return response
