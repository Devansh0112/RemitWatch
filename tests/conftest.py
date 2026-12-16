import json
import socket
from pathlib import Path

import pytest

from remitwatch.models import Remittance

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden" / "remittances.json"


@pytest.fixture
def golden_remits():
    return {r["claim_id"]: Remittance.model_validate(r) for r in json.loads(GOLDEN.read_text())}


def _refuse_network(*args, **kwargs):
    raise RuntimeError("network access is disabled in tests")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """No test may open a network connection (non-negotiable 7: no live model calls)."""
    monkeypatch.setattr(socket.socket, "connect", _refuse_network)
    monkeypatch.setattr(socket.socket, "connect_ex", _refuse_network)


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """No test sees a real API key or the live-run approval."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("EVAL_LIVE_APPROVED", raising=False)
    from remitwatch.llm import live

    monkeypatch.setattr(live, "_confirmed", False)  # a "y" in one test never carries into another
