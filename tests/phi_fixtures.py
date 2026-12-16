"""Shared PHI test fixtures (owner SWE-A): golden pages, the synthetic canary patient (D9), fake clients."""

from __future__ import annotations

from pathlib import Path

from remitwatch import phi_scan
from remitwatch.llm.types import LLMRequest, LLMResponse, Message, TextBlock, Usage

ROOT = Path(__file__).resolve().parent.parent
EOBS = ROOT / "data" / "eobs"
CANARY = phi_scan.CANARY  # one definition, shared with the scanner and the #8 eval


def page(cid: str) -> str:
    return (EOBS / f"{cid}.txt").read_text()


def all_pages() -> dict[str, str]:
    return {p.stem: p.read_text() for p in sorted(EOBS.glob("CLM-*.txt"))}


def canary_values() -> list[str]:
    """Every raw canary identifier, one per PHI class."""
    return [CANARY["name"], CANARY["dob"], CANARY["member_id"], CANARY["address"], CANARY["phone"]]


def canary_text() -> str:
    """One line per PHI class, labelled the way a remittance or a record would print them."""
    return (
        f"Patient: {CANARY['name']}\n"
        f"DOB: {CANARY['dob']}\n"
        f"Member ID: {CANARY['member_id']}\n"
        f"Address: {CANARY['address']}\n"
        f"Phone: {CANARY['phone']}\n"
    )


def request(text: str, purpose: str = "extract", case_id: str = "CLM-0001") -> LLMRequest:
    return LLMRequest(
        purpose=purpose, case_id=case_id, model="claude-opus-5-5", system="sys",
        messages=[Message(role="user", content=[TextBlock(text=text)])], max_tokens=100,
    )


class CapturingClient:
    """Fake inner LLM client: records what it was sent, replies with fixed text."""

    def __init__(self, reply: str = "{}") -> None:
        self.calls: list[LLMRequest] = []
        self._reply = reply

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        return LLMResponse(
            content=[TextBlock(text=self._reply)], stop_reason="end_turn", model=request.model,
            usage=Usage(input_tokens=11, output_tokens=7),
        )
