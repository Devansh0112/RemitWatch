"""docs/verifier.md: the E1-E18 inventory table, the rule table, length and link rules (V8-AC1..AC3)."""

from __future__ import annotations

import re
from pathlib import Path

from remitwatch.verifier.models import RULE_IDS

DOC = Path(__file__).resolve().parent.parent / "docs" / "verifier.md"


def _text() -> str:
    return DOC.read_text(encoding="utf-8")


def _rows(heading: str) -> list[list[str]]:
    """Body rows of the first table under `## <heading>`, split into cells."""
    section = _text().split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = [l for l in section.splitlines() if l.startswith("|")]
    return [[c.strip() for c in r.strip("|").split("|")] for r in rows[2:]]


def test_at_most_70_lines():  # cap raised to 70 (DECISIONS, Derrick)
    assert len(_text().splitlines()) <= 70


def test_inventory_table_lists_e1_to_e18_once_with_a_disposition():
    seen: list[int] = []
    for cells in _rows("Inventory"):
        assert len(cells) == 4, cells
        ids = [int(n) for n in re.findall(r"E(\d+)", cells[0])]
        assert ids, cells
        seen += ids
        assert re.search(r"\b(KEPT|MOVED)\b", cells[2]), cells
    assert sorted(seen) == list(range(1, 19))


def test_inventory_rule_ids_are_real():
    for cells in _rows("Inventory"):
        for rid in re.findall(r"\b(?:SPAN|CODE|R)-[A-Z-]+[A-Z]\b|EXTRACT-FAILED|DUP-CLAIM|SCHEMA", cells[3]):
            assert rid in RULE_IDS, rid


def test_rule_table_names_every_rule_id():
    named = {rid for cells in _rows("Rules") for rid in re.findall(r"[A-Z]+(?:-[A-Z]+)+|SCHEMA", cells[0])}
    assert named == set(RULE_IDS)


def test_appendix_links_use_a_n_text_and_resolve():
    text = _text()
    refs = re.findall(r"\(\[(A\d+)\]\(#(a\d+-[a-z0-9-]+)\)\)", text)
    assert refs, "at least one appendix reference"
    anchors = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-")
               for h in re.findall(r"^### (.+)$", text, re.M)}
    for label, anchor in refs:
        assert anchor in anchors and anchor.startswith(label.lower() + "-"), anchor
    assert "([why](" not in text


def test_outside_links_live_only_in_the_appendix():
    body, _, appendix = _text().partition("\n## Appendix\n")
    assert "http" not in body
    assert re.search(r"\]\(https://x12\.org/", appendix)
