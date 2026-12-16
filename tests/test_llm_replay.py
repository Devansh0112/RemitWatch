from pathlib import Path

import pytest

from remitwatch.extractor import ExtractionResult, extract
from remitwatch.extractor.llm_reader import LLMPageReader
from remitwatch.llm.replay import ReplayClient, load_extraction_replays
from remitwatch.llm.types import LLMError, LLMRequest, Message, TextBlock
from remitwatch.reference import load_reference_data

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5"
REF = load_reference_data()


def _req(purpose="extract", case_id="CLM-0001", text="x"):
    return LLMRequest(purpose=purpose, case_id=case_id, model="m", system="s", max_tokens=1,
                      messages=[Message(role="user", content=[TextBlock(text=text)])])


def test_replay_by_case_id_not_text():
    page = (ROOT / "data" / "eobs" / "CLM-0001.txt").read_text(encoding="utf-8")
    replies, model = load_extraction_replays(RUN)
    client = ReplayClient(replies, model)
    a = client.complete(_req(text=page))
    b = client.complete(_req(text=page.replace("A", "B", 1)))
    assert a == b
    assert a.stop_reason == "end_turn" and a.usage.input_tokens == 0 and a.usage.output_tokens == 0
    assert a.model == "claude-opus-5-5"


def test_missing_case_raises_llm_error():
    client = ReplayClient({("extract", "CLM-0001"): "{}"}, "m")
    with pytest.raises(LLMError, match="CLM-9999"):
        client.complete(_req(case_id="CLM-9999"))
    with pytest.raises(LLMError):
        client.complete(_req(purpose="explain", case_id="CLM-0001"))


class _SavedRaw:
    """The legacy --replay path: hand extract() the saved raw reply directly."""

    def __init__(self, raw, model):
        self.raw, self.model = raw, model

    def read(self, labeled_page):
        return self.raw, self.model


def test_replay_extract_equals_saved_for_50():
    # Saved `claims` were produced by older extraction code (CLM-0012 predates the counting fix),
    # so the reference is extract() over the same saved raw reply, fed directly.
    replies, model = load_extraction_replays(RUN)
    assert len(replies) == 50 and model == "claude-opus-5-5"
    client = ReplayClient(replies, model)
    for path in sorted(RUN.glob("CLM-*.json")):
        cid = path.stem
        saved = ExtractionResult.model_validate_json(path.read_text())
        page = (ROOT / "data" / "eobs" / f"{cid}.txt").read_text(encoding="utf-8")
        got = extract(page, LLMPageReader(client, cid, model), REF)
        want = extract(page, _SavedRaw(saved.audit.raw_reply, saved.audit.model), REF)
        assert got == want, cid
        assert got.audit.raw_reply == saved.audit.raw_reply and got.audit.model == saved.audit.model
        assert got.audit.source_sha256 == saved.audit.source_sha256
