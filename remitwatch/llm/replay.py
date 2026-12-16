"""Fixture replay client (PLAN 3.1, D3): replies keyed on (purpose, case_id), never on prompt text.

Keying on ids keeps recorded replies usable after the outbound prompt is redacted.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict, deque
from pathlib import Path

from remitwatch.extractor.service import ExtractionResult
from remitwatch.llm.types import LLMClient, LLMError, LLMRequest, LLMResponse, Purpose, TextBlock, Usage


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


# ---------------------------------------------------------------------------------------------------------
# Record and replay of live runs (so the one live run can be replayed at $0, extraction AND explainer)
# ---------------------------------------------------------------------------------------------------------



CALLS_FILE = "calls.jsonl"


def request_sha256(request: LLMRequest) -> str:
    """sha256 of the canonical JSON of the request as it would leave the process."""
    canonical = json.dumps(request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _key(purpose: str, case_id: str, step: int) -> tuple[str, str, int]:
    return purpose, case_id, step


class RecordingClient:
    """Sits INSIDE RedactingClient, around the live client: MeteredClient(RedactingClient(RecordingClient(live))).

    Appends one JSON line per call to `path`, flushed and fsynced before the response is returned, so a crash
    keeps every call recorded so far. The request is the redacted one that left the process; the response is
    the LLMResponse exactly as the pipeline received it (all blocks, including thinking / redacted_thinking).
    Response bodies are not redacted here (they must replay byte-exact); the final PHI scan covers the file.
    A failed call is recorded with `error` so a replay reproduces it.
    """

    def __init__(self, inner: LLMClient, path: Path) -> None:
        self._inner = inner
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, row: dict) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def complete(self, request: LLMRequest) -> LLMResponse:
        row = {"purpose": request.purpose, "case_id": request.case_id, "step": request.step,
               "model": request.model, "request_sha256": request_sha256(request),
               "request": request.model_dump(mode="json"), "response": None, "error": None, "usage": None}
        try:
            response = self._inner.complete(request)
        except LLMError as exc:
            self._write({**row, "error": str(exc)})
            raise
        self._write({**row, "response": response.model_dump(mode="json"),
                     "usage": response.usage.model_dump(mode="json")})
        return response


class RecordedReplayClient:
    """Replays a recording keyed on (purpose, case_id, step), in recorded order for repeated keys.

    Drift (the request we would send now hashes differently from the recorded one) is listed in `drifts`; it
    fails that call closed (LLMError) unless allow_drift. A call with no recording is listed in `missing` and
    fails as an LLMError, so it becomes an error for that case, never a crash. Never touches the network.
    """

    def __init__(self, path: Path, *, allow_drift: bool = False) -> None:
        self.path = Path(path)
        self.allow_drift = allow_drift
        self._rows: dict[tuple[str, str, int], deque] = defaultdict(deque)
        self.truncated = False  # the final line was cut off (process killed mid-write) and dropped
        numbered = [(n, line) for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1)
                    if line.strip()]
        for i, (n, line) in enumerate(numbered):
            try:
                row = json.loads(line)
                key = _key(row["purpose"], row["case_id"], int(row["step"]))
            except (ValueError, KeyError, TypeError) as exc:
                if i == len(numbered) - 1:
                    self.truncated = True
                    break
                raise ValueError(f"{self.path}: malformed recording at line {n} ({type(exc).__name__})") from None
            self._rows[key].append(row)
        self.drifts: list[str] = []
        self.missing: list[str] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        label = f"{request.purpose} {request.case_id} step {request.step}"
        queue = self._rows.get(_key(request.purpose, request.case_id, request.step))
        if not queue:
            self.missing.append(label)
            raise LLMError(f"no recorded call for {label}")
        row = queue.popleft()
        if row["request_sha256"] != request_sha256(request):
            self.drifts.append(label)
            if not self.allow_drift:
                raise LLMError(f"request drift for {label}: not replayed")
        if row.get("error") is not None or row.get("response") is None:
            raise LLMError(f"recorded failure: {row.get('error')}")
        return LLMResponse.model_validate(row["response"])
