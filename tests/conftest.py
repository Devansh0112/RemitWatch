import json
from pathlib import Path

import pytest

from remitwatch.models import Remittance

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden" / "remittances.json"


@pytest.fixture
def golden_remits():
    return {r["claim_id"]: Remittance.model_validate(r) for r in json.loads(GOLDEN.read_text())}
