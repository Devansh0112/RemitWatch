"""Fixture replay client (PLAN 3.1, D3): replies keyed on (purpose, case_id), never on prompt text.

Keying on ids keeps recorded replies usable after the outbound prompt is redacted.
"""

from __future__ import annotations

from pathlib import Path

from remitwatch.extractor.service import ExtractionResult
from remitwatch.llm.types import LLMError, LLMRequest, LLMResponse, Purpose, TextBlock, Usage


class ReplayClient:
    def __init__(self, replies: dict[tuple[Purpose, str], str], model: str) -> None:
        self._replies = dict(replies)
        self.model = model

    def complete(self, request: LLMRequest) -> LLMResponse:
        key = (request.purpose, request.case_id)
        try:
            text = self._replies[key]
        except KeyError:
            raise LLMError(f"no recorded reply for {request.purpose} {request.case_id}") from None
        return LLMResponse(content=[TextBlock(text=text)], stop_reason="end_turn", model=self.model,
                           usage=Usage(input_tokens=0, output_tokens=0))


def load_extraction_replays(run_dir: Path) -> tuple[dict[tuple[Purpose, str], str], str]:
    """Read audit.raw_reply and audit.model from run_dir/CLM-*.json. Pages without a reply are skipped."""
    replies: dict[tuple[Purpose, str], str] = {}
    models: set[str] = set()
    for path in sorted(Path(run_dir).glob("CLM-*.json")):
        audit = ExtractionResult.model_validate_json(path.read_text(encoding="utf-8")).audit
        if audit.raw_reply is None:
            continue
        replies[("extract", path.stem)] = audit.raw_reply
        if audit.model:
            models.add(audit.model)
    if len(models) != 1:
        raise ValueError(f"{run_dir}: expected one recorded model, found {sorted(models)}")
    return replies, models.pop()
