"""One-implementation guarantee (PLAN section 1, owner Arjun): extraction BUILDS, the verifier DECIDES.

(1) extraction holds no rule logic; (2) imports point one way (direct imports, by AST: the extractor package
__init__ pulls in build/readers/llm_reader transitively, so a sys.modules check could never pass);
(3) shared helpers are defined once; (4) one registry entry per non-routing rule id; (5) rule-id string
literals live only in the verifier; plus V1-AC6 (only verifiable Span proofs reach the matcher).
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from remitwatch.extraction import Span
from remitwatch.extractor import extract
from remitwatch.verifier.models import RULE_IDS
from remitwatch.verifier.registry import REGISTRY
from tests.oracle_fixtures import claim_ids, page, proofs
from tests.test_verifier_spans import REF, _fixture_raw

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "remitwatch"
EXTRACTOR = PKG / "extractor"
VERIFIER = PKG / "verifier"
RULE_ID = re.compile(r"^(SPAN|CODE|R)-[A-Z-]+$")


def _trees(folder: Path):
    for path in sorted(folder.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imports(tree: ast.AST) -> set[str]:
    """Every module a file imports directly, with `from a import b` also giving `a.b`."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
            out |= {f"{node.module}.{a.name}" for a in node.names}
    return out


# ---------------------------------------------------------------- (1) no rule logic left in extraction

def test_extractor_checks_module_is_gone():
    assert not (EXTRACTOR / "checks.py").exists()


def test_extractor_has_no_rule_calls():
    bad: list[str] = []
    for path, tree in _trees(EXTRACTOR):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name in {"agrees", "carc", "rarc", "group_code"} or name.startswith("check_"):
                    bad.append(f"{path.name}:{node.lineno} calls {name}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("check_"):
                bad.append(f"{path.name}:{node.lineno} defines {node.name}")
            elif isinstance(node, ast.Name) and node.id == "_TOTALS_ROW":
                bad.append(f"{path.name}:{node.lineno} uses _TOTALS_ROW")
    assert bad == []


def test_extractor_grep_v1_ac2():
    # V1-AC2 literally: no ref.carc( / ref.rarc( / UnknownCode in remitwatch/extractor.
    pattern = re.compile(r"ref\.(carc|rarc)\(|UnknownCode")
    assert [p.name for p in EXTRACTOR.rglob("*.py") if pattern.search(p.read_text(encoding="utf-8"))] == []


# ---------------------------------------------------------------- (2) one direction

def test_extractor_never_imports_the_verifier():
    bad = {f"{p.name}: {m}" for p, t in _trees(EXTRACTOR) for m in _imports(t) if m.startswith("remitwatch.verifier")}
    assert bad == set()


FORBIDDEN_IN_VERIFIER = ("remitwatch.extractor.build", "remitwatch.extractor.readers", "remitwatch.extractor.llm_reader",
                         "remitwatch.llm", "remitwatch.agent", "remitwatch.matcher", "anthropic")


def test_verifier_imports_no_llm_reader_matcher_or_agent():
    bad = {f"{p.name}: {m}" for p, t in _trees(VERIFIER) for m in _imports(t)
           if any(m == f or m.startswith(f + ".") for f in FORBIDDEN_IN_VERIFIER)}
    assert bad == set()


def test_import_checker_sees_from_imports():
    tree = ast.parse("from remitwatch import llm\nfrom remitwatch.extractor import build as b\nimport anthropic.types")
    assert {"remitwatch.llm", "remitwatch.extractor.build", "anthropic.types"} <= _imports(tree)


# ---------------------------------------------------------------- (3) shared helpers defined once

def test_shared_helpers_defined_exactly_once():
    defs: dict[str, list[str]] = {"find_quote": [], "agrees": [], "parse_money": [], "Span.verify": []}
    for path, tree in _trees(PKG):
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in defs:
                defs[node.name].append(path.name)
            if isinstance(node, ast.ClassDef) and node.name == "Span":
                defs["Span.verify"] += [path.name for b in node.body
                                        if isinstance(b, ast.FunctionDef) and b.name == "verify"]
    assert defs == {"find_quote": ["locate.py"], "agrees": ["values.py"], "parse_money": ["values.py"],
                    "Span.verify": ["extraction.py"]}


# ---------------------------------------------------------------- (4) one function per rule id

def test_registry_has_one_function_per_non_routing_rule():
    assert set(REGISTRY) == RULE_IDS - {"EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA"}
    fns = list(REGISTRY.values())
    assert len({id(f) for f in fns}) == len(fns)
    assert len({f"{f.__module__}.{f.__qualname__}" for f in fns}) == len(fns)


# ---------------------------------------------------------------- (5) rule-id literals only in the verifier

def test_rule_id_literals_only_in_the_verifier():
    """String literals in code (remitwatch/, scripts/) and JSON data (evals/, refdata/) outside the verifier.

    Allowed homes (PLAN 1 (5)): remitwatch/verifier, tests, evals/cases/verifier.json, docs/verifier.md.
    """
    bad: list[str] = []
    for folder in (PKG, ROOT / "scripts"):
        for path, tree in _trees(folder):
            if VERIFIER in path.parents:
                continue
            bad += [f"{path.relative_to(ROOT)}:{n.lineno} {n.value}" for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and RULE_ID.match(n.value)]

    def strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, dict):
            for k, v in obj.items():
                yield k
                yield from strings(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from strings(v)

    allowed = {ROOT / "evals" / "cases" / "verifier.json"}
    for path in sorted([*(ROOT / "evals").rglob("*.json"), *(PKG / "refdata").rglob("*.json")]):
        if path in allowed:
            continue
        bad += [f"{path.relative_to(ROOT)} {s}" for s in strings(json.loads(path.read_text(encoding="utf-8")))
                if RULE_ID.match(s)]
    assert bad == []


# ---------------------------------------------------------------- V1-AC6: only verifiable spans reach the matcher

class _Static:
    def __init__(self, raw: str):
        self.raw = raw

    def read(self, labeled_page: str) -> tuple[str, str]:
        return self.raw, "fixture"


def test_fixture_remittances_hold_only_verifiable_span_proofs():
    raw = _fixture_raw()
    for cid in claim_ids():
        out = extract(page(cid), _Static(raw[cid]), REF)
        (claim,) = [c for c in out.claims if c.reported_claim_id == cid]
        remit = claim.result.remittance
        assert remit is not None and remit.lines_in_review == [], cid
        assert all(isinstance(p, Span) for p in proofs(remit)), cid
        assert remit.verify(page(cid)) == [], cid
