"""The golden scripted model (D5) drives all 9 denied lines to pending_approval proposals (P2-5)."""

from __future__ import annotations

from remitwatch.agent import loop, scripted
from remitwatch.agent.proposals import ProposalStore
from remitwatch.llm.guard import PromptLog, RedactingClient
from tests import agent_fixtures as fx


def test_golden_client_9_completed(tmp_path):
    store = fx.store()
    log = PromptLog()
    client = RedactingClient(scripted.golden_client(store, fx.ref()), log)  # the fixture-mode stack shape
    proposals = ProposalStore(tmp_path / "proposals.jsonl")
    outs = loop.explain_denials(fx.matches(), client=client, store=store, ref=fx.ref(), model="claude-opus-5-5",
                                proposals=proposals, run_id="gold")
    assert [(o.status, o.model_calls, o.tool_calls) for o in outs] == [("completed", 3, 2)] * 9
    assert len(proposals) == 9 and len(log.requests) == 27
    assert {(p.claim_id, p.line_number) for p in proposals.all()} == set(fx.DENIED_LINES)
    key = fx.answer_key()
    for p in proposals.all():
        assert p.status == "pending_approval"
        (exp,) = [l.denial for l in key.claims[p.claim_id].lines if l.line_number == p.line_number]
        assert (p.group_code, p.carc, p.rarcs, p.category) == (exp.group_code, exp.carc, exp.rarcs, exp.category)
        page = store.page(p.claim_id)
        remit = [c for c in p.citations if c.source == "remittance_span"]
        assert remit, p.claim_id
        for c in remit:
            assert c.span == store.spans(p.claim_id)[c.ref] and c.span.text == c.quote and c.span.verify(page)
        assert p.tokens_used <= 20_000
    by = {p.claim_id: p for p in proposals.all()}
    assert "CO-97" in by["CLM-0019"].explanation and "M80" in by["CLM-0019"].explanation
    assert "CO-16" in by["CLM-0022"].explanation and "N290" in by["CLM-0022"].explanation
    # Running again over the same store adds nothing (idempotency keys, P2-3 AC2).
    again = ProposalStore(tmp_path / "proposals.jsonl")
    loop.explain_denials(fx.matches(), client=scripted.golden_client(store, fx.ref()), store=store, ref=fx.ref(),
                         model="claude-opus-5-5", proposals=again, run_id="gold-2")
    assert len(again) == 9 and len((tmp_path / "proposals.jsonl").read_text().splitlines()) == 9
