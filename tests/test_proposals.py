"""ProposalStore: inert, idempotent, writes only the given JSONL path, redacted (P2-3, D10)."""

from __future__ import annotations

import json

from remitwatch import redact
from remitwatch.agent import models
from remitwatch.agent.proposals import ProposalStore


def _exp(claim_id: str = "CLM-0003", text: str = "CO-197 means prior auth was missing.") -> models.DenialExplanation:
    task = models.DenialTask(claim_id=claim_id, line_number=1, group_code="CO", carc="197", rarcs=[],
                             category="prior_auth")
    return models.DenialExplanation(
        claim_id=claim_id, line_number=1, group_code="CO", carc="197", rarcs=[], category="prior_auth",
        explanation=text, citations=[models.Citation(source="reference_table", ref="carc:197", quote="q")],
        fix=models.ProposedFix(action="retro_auth_or_appeal", detail="d"),
        idempotency_key=models.idempotency_key(task), agent_run_id="run-1", steps_used=3, tokens_used=10)


def test_add_twice_one_record(tmp_path):
    path = tmp_path / "proposals.jsonl"
    store = ProposalStore(path)
    e = _exp()
    k1 = store.add(e)
    k2 = store.add(e.model_copy(update={"agent_run_id": "run-2"}))
    assert k1 == k2 == e.idempotency_key
    assert len(store) == 1 and store.all() == [e]
    assert len(path.read_text().splitlines()) == 1
    store.add(_exp("CLM-0006"))
    assert len(store) == 2
    # A new store over the same file keeps the keys: a rerun adds nothing.
    again = ProposalStore(path)
    assert len(again) == 2
    again.add(e)
    assert len(path.read_text().splitlines()) == 2
    mem = ProposalStore()
    mem.add(e)
    mem.add(e)
    assert len(mem) == 1


def test_writes_only_given_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "out" / "run" / "proposals.jsonl"
    store = ProposalStore(path)
    store.add(_exp())
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert files == ["out/run/proposals.jsonl"]
    row = json.loads(path.read_text())
    assert row["status"] == "pending_approval" and row["idempotency_key"] == _exp().idempotency_key
    mem = ProposalStore()
    mem.add(_exp("CLM-0006"))
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()) == files


def test_stored_redacted(tmp_path, monkeypatch):
    seen = []

    def fake_redact_obj(obj):
        seen.append(obj)
        out = json.loads(json.dumps(obj))
        out["explanation"] = out["explanation"].replace("SYN-CANARY ZED", "[NAME]")
        return out

    monkeypatch.setattr(redact, "redact_obj", fake_redact_obj)
    path = tmp_path / "p.jsonl"
    ProposalStore(path).add(_exp(text="CO-197 for SYN-CANARY ZED."))
    assert seen, "redact.redact_obj was not called"
    text = path.read_text()
    assert "SYN-CANARY" not in text and "[NAME]" in text
