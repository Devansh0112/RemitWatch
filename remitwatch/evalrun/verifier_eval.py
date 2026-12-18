"""Verifier eval (owner Ben (SWE-B)): mutation cases for failure modes #1 and #2, plus traps that must pass.

Cases live in evals/cases/verifier.json (PLAN section 2 "Eval case format"). Each case starts from the golden
extraction of one claim (its oracle reply in data/eobs/oracle.json, plus the rendered page) and applies ONE
declared mutation. Pipeline per case: oracle reply -> mutate -> extract(page', <static reader returning the
mutated JSON>, ref) -> optional post-assembly op (shift_span) -> verify. No LLM, no reader client, no network.

Pass rule (BACKLOG V7-AC3): a #1/#2 case passes iff status == "review",
expected_rule_ids <= rule ids <= expected_rule_ids | allowed_extra_rule_ids, and every expected_fields path carries
a finding with an expected rule id; a trap passes iff status == "pass".
(No #2 case allows both swap and order ids, so the subset rule also fails a case where both fire; rule-id
literals live only in the verifier package, its tests, the case file and docs.) Outcomes carry rule ids only.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from remitwatch.extraction import ExtractedRemittance
from remitwatch.extractor.locate import count_tokens, find_quote, line_bounds
from remitwatch.extractor.reply import ModelReply
from remitwatch.extractor.service import ExtractionResult, extract
from remitwatch.extractor.values import parse_date, parse_money
from remitwatch.reference import ReferenceData
from remitwatch.verifier.models import RULE_IDS, ClaimContext, Rule, VerifierResult

ROOT = Path(__file__).resolve().parents[2]
VERIFIER_CASES = ROOT / "evals" / "cases" / "verifier.json"
EOBS = ROOT / "data" / "eobs"
GOLDEN = ROOT / "data" / "golden"
NOT_BUILT = (NotImplementedError, ImportError)
READER_MODEL = "verifier-eval-mutation"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


FailureMode = Literal["1", "2", "trap"]
Op = Literal["set_value", "set_quoted", "swap", "drop", "add_line", "edit_page", "shift_span", "set_context"]


# op -> (required keys, optional keys). Any other key is an error: a typo must not build the golden reply unchanged.
MUTATION_KEYS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "set_value": (frozenset({"path", "value"}), frozenset()),
    "set_quoted": (frozenset({"path"}), frozenset({"value", "text", "line", "occurrence"})),
    "swap": (frozenset({"a", "b"}), frozenset()),
    "drop": (frozenset({"path"}), frozenset()),
    "add_line": (frozenset({"line"}), frozenset({"at"})),
    "edit_page": (frozenset(), frozenset({"edits", "path", "text", "value"})),
    "shift_span": (frozenset({"path", "k"}), frozenset()),
    "set_context": (frozenset(), frozenset({"date_of_service", "coverage_end"})),
}
EDIT_KEYS = (frozenset({"path", "text"}), frozenset({"value"}))


def _check_keys(where: str, keys: set[str], required: frozenset[str], optional: frozenset[str]) -> None:
    if missing := required - keys:
        raise ValueError(f"{where}: missing keys {sorted(missing)}")
    if unknown := keys - required - optional:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}")


class Mutation(BaseModel):
    """One declared op. Its other keys are checked per op (MUTATION_KEYS): unknown or missing keys are rejected."""
    model_config = ConfigDict(extra="allow")
    op: Op

    @model_validator(mode="after")
    def _keys(self) -> Mutation:
        extra = dict(self.model_extra or {})
        _check_keys(self.op, set(extra), *MUTATION_KEYS[self.op])
        if self.op == "set_quoted" and len(extra) < 2:
            raise ValueError("set_quoted: set at least one of value, text, line, occurrence")
        if self.op == "set_context" and len(extra) != 1:
            raise ValueError("set_context changes exactly one of date_of_service, coverage_end")
        if self.op == "edit_page":
            edits = extra["edits"] if "edits" in extra else [extra]
            if "edits" in extra and set(extra) != {"edits"}:
                raise ValueError("edit_page: give either edits or one path/text edit, not both")
            if not isinstance(edits, list) or not edits:
                raise ValueError("edit_page: edits must be a non-empty list")
            for e in edits:
                if not isinstance(e, dict):
                    raise ValueError("edit_page: each edit is an object")
                _check_keys("edit_page edit", set(e), *EDIT_KEYS)
        return self


class EvalCase(_Strict):
    id: str
    failure_mode: FailureMode
    base_claim: str
    mutation: Mutation
    expected_status: Literal["pass", "review"]
    expected_rule_ids: list[str]
    allowed_extra_rule_ids: list[str] = Field(default_factory=list)
    expected_fields: list[str] = Field(default_factory=list)  # #1/#2: an expected rule id fires on each of these
    description: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> EvalCase:
        unknown = (set(self.expected_rule_ids) | set(self.allowed_extra_rule_ids)) - RULE_IDS
        if unknown:
            raise ValueError(f"{self.id}: unknown rule ids {sorted(unknown)}")
        if self.failure_mode == "trap":
            if self.expected_status != "pass" or self.expected_rule_ids or self.allowed_extra_rule_ids \
                    or self.expected_fields:
                raise ValueError(f"{self.id}: a trap expects pass with no rule ids")
        elif self.expected_status != "review" or not self.expected_rule_ids:
            raise ValueError(f"{self.id}: a #1/#2 case expects review with at least one rule id")
        return self


class CaseOutcome(_Strict):
    """One case's verdict. rule_ids only (sorted, unique): never found/expected/span text."""
    id: str
    failure_mode: FailureMode
    expected_status: Literal["pass", "review"]
    status: Literal["pass", "review"] | None   # None: the case could not be built or verified (error)
    rule_ids: list[str]
    passed: bool
    error: str | None = None


class VerifierEvalScores(_Strict):
    mode1_caught: int
    mode1_total: int
    mode2_caught: int
    mode2_total: int
    traps_passed: int
    traps_total: int
    failures: list[str]                 # "<id>: <why>", ids and rule ids only
    cases: list[CaseOutcome] = []

    @property
    def catch_rate(self) -> float | None:
        """history.csv verifier_catch_rate: #1 and #2 cases sent to review with the expected rule ids."""
        total = self.mode1_total + self.mode2_total
        return (self.mode1_caught + self.mode2_caught) / total if total else None

    @property
    def trap_pass(self) -> float | None:
        return self.traps_passed / self.traps_total if self.traps_total else None


# ---------- the golden extraction and its paths ----------

MONEY_FIELDS = frozenset({"billed_amount", "allowed_amount", "paid_amount", "amount", "total_billed", "total_paid"})
HEADER_QUOTED = ("claim_id", "payer_name", "remit_date", "payer_claim_control_number", "total_billed", "total_paid")
LINE_QUOTED = ("cpt", "billed_amount", "allowed_amount", "paid_amount")
ADJ_QUOTED = ("group_code", "carc", "amount")


def load_cases(path: Path = VERIFIER_CASES) -> list[EvalCase]:
    cases = [EvalCase.model_validate(c) for c in json.loads(Path(path).read_text(encoding="utf-8"))]
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate case ids")
    return cases


def golden(claim_id: str) -> tuple[dict, str]:
    """(the oracle reply claim as plain JSON, the rendered page) for one golden claim."""
    oracle = json.loads((EOBS / "oracle.json").read_text(encoding="utf-8"))
    claims = oracle[claim_id]["claims"]
    if len(claims) != 1:
        raise ValueError(f"{claim_id}: expected one claim in the oracle reply")
    return copy.deepcopy(claims[0]), (EOBS / f"{claim_id}.txt").read_text(encoding="utf-8")


def _resolve(claim: dict, path: str) -> tuple[Any, Any]:
    """(container, key) for a reply path: header field, lines.N (1-based), adjustments.i / rarcs.i (0-based)."""
    parts = path.split(".")
    node: Any = claim
    i = 0
    while i < len(parts) - 1:
        part = parts[i]
        node = node[part]
        if part in ("lines", "adjustments", "rarcs"):
            i += 1
            index = int(parts[i]) - (1 if part == "lines" else 0)
            if index < 0:
                raise ValueError(f"bad path {path!r}")
            if i == len(parts) - 1:
                return node, index
            node = node[index]
        i += 1
    if parts[-1].isdigit():
        raise ValueError(f"bad path {path!r}")
    return node, parts[-1]


def get_path(claim: dict, path: str) -> Any:
    container, key = _resolve(claim, path)
    if isinstance(container, list) and not 0 <= key < len(container):
        raise ValueError(f"no element at {path!r}")
    return container[key]


def _set_path(claim: dict, path: str, value: Any) -> None:
    container, key = _resolve(claim, path)
    container[key] = value


def quoted_values(claim: dict) -> list[tuple[str, dict]]:
    """Every QuotedValue in a reply claim, with its path (null fields skipped)."""
    out = [(f, claim[f]) for f in HEADER_QUOTED if claim.get(f) is not None]
    for n, line in enumerate(claim["lines"], start=1):
        out += [(f"lines.{n}.{f}", line[f]) for f in LINE_QUOTED if line.get(f) is not None]
        for i, adj in enumerate(line["adjustments"]):
            out += [(f"lines.{n}.adjustments.{i}.{f}", adj[f]) for f in ADJ_QUOTED]
        out += [(f"lines.{n}.rarcs.{i}", r) for i, r in enumerate(line["rarcs"])]
    return out


def kind_of(path: str) -> str:
    leaf = path.rsplit(".", 1)[-1]
    return "money" if leaf in MONEY_FIELDS else "date" if leaf == "remit_date" else "text"


def _normal_value(path: str, text: str) -> str:
    """The value a correct reader reports for printed text (money 2 dp, dates ISO, codes as printed)."""
    kind = kind_of(path)
    if kind == "money":
        money = parse_money(text)
        if money is None:
            raise ValueError(f"{path}: not an amount")
        return f"{money:.2f}"
    if kind == "date":
        parsed = parse_date(text)
        if parsed is None:
            raise ValueError(f"{path}: not a remit date")
        return parsed.isoformat()
    return text


def _locate(page: str, qv: dict, path: str) -> int:
    q = qv["quote"]
    span = find_quote(page, q["line"], q["text"], q["occurrence"])
    if span is None and path in ("total_billed", "total_paid"):
        span = find_quote(page, q["line"], q["text"], 1)  # totals are value-only proofs (CLM-0027 ruling)
    if span is None:
        raise ValueError(f"{path}: golden quote not found on the page")
    return span.start


def _edit_page(claim: dict, page: str, edits: list[dict]) -> str:
    """Replace the printed text at each quoted value's span and make the reply say the same thing.

    Every quote on an edited line gets its occurrence recounted from its (shifted) position, so the reply stays
    grounded exactly as a correct reader would report it. "value": null makes a nullable field null (the page
    then prints e.g. "—" there)."""
    located = {path: _locate(page, qv, path) for path, qv in quoted_values(claim)}
    edited_lines: set[str] = set()
    for edit in edits:
        path, new = edit["path"], edit["text"]
        qv = get_path(claim, path)
        start, old = located[path], qv["quote"]["text"]
        if "\n" in new or not new:
            raise ValueError(f"{path}: an edit must be non-empty text on one line")
        page = page[:start] + new + page[start + len(old):]
        delta = len(new) - len(old)
        located = {p: (s + delta if s > start else s) for p, s in located.items()}
        edited_lines.add(qv["quote"]["line"])
        if "value" in edit and edit["value"] is None:
            _set_path(claim, path, None)
            del located[path]
            continue
        qv["quote"]["text"] = new
        qv["value"] = edit.get("value", _normal_value(path, new))
    bounds = line_bounds(page)
    for path, qv in quoted_values(claim):
        q = qv["quote"]
        if q["line"] not in edited_lines:
            continue
        line_start, line_end = bounds[int(q["line"][1:]) - 1]
        tokens = count_tokens(page[line_start:line_end], q["text"])
        pos = located[path] - line_start
        if pos not in tokens:
            raise ValueError(f"{path}: the edit left this quote without a whole-token match")
        q["occurrence"] = tokens.index(pos) + 1
    return page


class BuiltCase(_Strict):
    case_id: str
    claim_id: str
    page: str
    reply: dict                      # the mutated ModelReply as plain JSON
    shift: dict | None = None        # post-assembly shift_span op
    context_update: dict | None = None


def build_case(case: EvalCase) -> BuiltCase:
    """Apply the case's one mutation to its golden extraction. Deterministic; reads only repo data."""
    claim, page = golden(case.base_claim)
    m = case.mutation.model_dump()
    op = m["op"]
    shift = context_update = None
    if op == "set_value":
        get_path(claim, m["path"])["value"] = m["value"]
    elif op == "set_quoted":
        qv = get_path(claim, m["path"])
        if "value" in m:
            qv["value"] = m["value"]
        for k in ("text", "line", "occurrence"):
            if k in m:
                qv["quote"][k] = m[k]
    elif op == "swap":
        a, b = get_path(claim, m["a"]), get_path(claim, m["b"])
        _set_path(claim, m["a"], b)
        _set_path(claim, m["b"], a)
    elif op == "drop":
        container, key = _resolve(claim, m["path"])
        get_path(claim, m["path"])
        if isinstance(container, list):
            del container[key]
        else:
            container[key] = None
    elif op == "add_line":
        claim["lines"].insert(m.get("at", len(claim["lines"])), m["line"])
    elif op == "edit_page":
        edits = m.get("edits") or [{k: v for k, v in m.items() if k != "op"}]
        page = _edit_page(claim, page, edits)
    elif op == "shift_span":
        shift = {"path": m["path"], "k": m["k"]}
    elif op == "set_context":
        context_update = {k: v for k, v in m.items() if k in ("date_of_service", "coverage_end")}
        if len(context_update) != 1:
            raise ValueError(f"{case.id}: set_context changes exactly one of date_of_service, coverage_end")
    reply = ModelReply.model_validate({"claims": [claim]}).model_dump(mode="json")  # still a valid reply shape
    if op == "shift_span" and m["k"] == 0:
        raise ValueError(f"{case.id}: shift_span by 0 changes nothing")
    if op not in ("shift_span", "set_context"):
        base_claim, base_page = golden(case.base_claim)
        base_reply = ModelReply.model_validate({"claims": [base_claim]}).model_dump(mode="json")
        if reply == base_reply and page == base_page:
            raise ValueError(f"{case.id}: the mutation changes nothing")
    return BuiltCase(case_id=case.id, claim_id=case.base_claim, page=page, reply=reply, shift=shift,
                     context_update=context_update)


class _StaticReader:
    """Returns the mutated reply for the page it was built for (no model, no client)."""

    def __init__(self, raw: str) -> None:
        self.raw = raw

    def read(self, labeled_page: str) -> tuple[str, str]:
        return self.raw, READER_MODEL


def shift_span(extraction: ExtractionResult, claim_id: str, path: str, k: int) -> ExtractionResult:
    """Move one assembled Span proof k characters (start and end), after assembly."""
    claims = list(extraction.claims)
    idx = next(i for i, c in enumerate(claims) if c.reported_claim_id == claim_id)
    remittance = claims[idx].result.remittance
    if remittance is None:
        raise ValueError(f"shift_span {path}: no assembled remittance")
    data = remittance.model_dump(mode="python")
    parts = path.split(".")
    node: Any = data
    if parts[0] == "lines":
        node = next(line for line in data["lines"] if line["line_number"] == int(parts[1]))
        parts = parts[2:]
    for part in parts:
        node = node[int(part)] if part.isdigit() else node[part]
    node["proof"]["start"] += k
    node["proof"]["end"] += k
    result = claims[idx].result.model_copy(update={"remittance": ExtractedRemittance.model_validate(data)})
    claims[idx] = claims[idx].model_copy(update={"result": result})
    return extraction.model_copy(update={"claims": claims})


def case_context(base: ClaimContext | None, update: dict | None) -> ClaimContext | None:
    if not update:
        return base
    if base is None:
        raise ValueError("set_context needs a claim context")
    if "date_of_service" in update:
        new = base.model_copy(update={"date_of_service": date.fromisoformat(update["date_of_service"])})
    else:
        end = date.fromisoformat(update["coverage_end"])
        new = base.model_copy(update={"coverages": [c.model_copy(update={"end": end}) for c in base.coverages]})
    if new == base:
        raise ValueError(f"set_context {update}: changes nothing")
    return new


Verify = Callable[..., VerifierResult]


def run_case(case: EvalCase, ref: ReferenceData, contexts: Mapping[str, ClaimContext], *,
             verify: Verify, rules: Mapping[str, Rule] | None = None) -> VerifierResult:
    built = build_case(case)
    extraction = extract(built.page, _StaticReader(json.dumps(built.reply)), ref)
    if built.shift is not None:
        extraction = shift_span(extraction, built.claim_id, built.shift["path"], built.shift["k"])
    context = case_context(contexts.get(built.claim_id), built.context_update)
    return verify(extraction, claim_id=built.claim_id, page=built.page, ref=ref, context=context, rules=rules)


def judge(case: EvalCase, verdict: VerifierResult) -> tuple[bool, str | None]:
    ids = sorted({f.rule_id for f in verdict.findings})
    if case.failure_mode == "trap":
        return (True, None) if verdict.status == "pass" else (False, f"trap held for review: {ids}")
    expected = set(case.expected_rule_ids)
    allowed = expected | set(case.allowed_extra_rule_ids)
    if verdict.status != "review":
        return False, "passed; expected review"
    if not expected <= set(ids):
        return False, f"missing {sorted(expected - set(ids))} (got {ids})"
    if not set(ids) <= allowed:
        return False, f"unexpected {sorted(set(ids) - allowed)} (got {ids})"
    on = {f.field for f in verdict.findings if f.rule_id in expected}
    if not set(case.expected_fields) <= on:  # the defect is caught on the field that was mutated, not elsewhere
        return False, f"{case.expected_rule_ids} not on {case.expected_fields}"
    return True, None


def run_verifier_eval(ref: ReferenceData, cases_path: Path = VERIFIER_CASES, *,
                      contexts: Mapping[str, ClaimContext] | None = None, rules: Mapping[str, Rule] | None = None,
                      verify: Verify | None = None) -> VerifierEvalScores:
    """Run every case. A verifier stub (NotImplementedError/ImportError) propagates, so the caller scores the
    eval as not run; any other per-case error fails that case. `rules` replaces the registry (mutation test)."""
    if verify is None:
        from remitwatch.verifier.core import verify as core_verify
        verify = core_verify
    if contexts is None:
        from remitwatch.verifier.context import load_claim_contexts
        contexts = load_claim_contexts(GOLDEN)
    outcomes: list[CaseOutcome] = []
    for case in load_cases(cases_path):
        status, ids = None, []
        try:
            verdict = run_case(case, ref, contexts, verify=verify, rules=rules)
        except NOT_BUILT:
            raise
        except Exception as exc:  # a broken case fails; the message names the error type only
            passed, error = False, f"case error: {type(exc).__name__}"
        else:
            status, ids = verdict.status, sorted({f.rule_id for f in verdict.findings})
            passed, error = judge(case, verdict)
        outcomes.append(CaseOutcome(id=case.id, failure_mode=case.failure_mode, expected_status=case.expected_status,
                                    status=status, rule_ids=ids, passed=passed, error=error))

    def count(mode: str) -> tuple[int, int]:
        mine = [o for o in outcomes if o.failure_mode == mode]
        return sum(o.passed for o in mine), len(mine)

    (m1c, m1t), (m2c, m2t), (tp, tt) = count("1"), count("2"), count("trap")
    return VerifierEvalScores(mode1_caught=m1c, mode1_total=m1t, mode2_caught=m2c, mode2_total=m2t, traps_passed=tp,
                              traps_total=tt, failures=[f"{o.id}: {o.error}" for o in outcomes if not o.passed],
                              cases=outcomes)
