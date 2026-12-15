"""Build the data for the site's /proof viewer from the saved live runs.

For each model in data/eobs/runs/, replay the saved raw model replies with the
current code (no model calls, no cost), score every page against the page key,
match every page that was not held whole, and write
site/public/proof/<model>.json.

    .venv/bin/python scripts/build_proof_viewer.py

The script checks that each replay reproduces the numbers in
docs/reports/live-accuracy-runs.md and exits non-zero if it does not.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from run_accuracy import SavedReplyReader  # noqa: E402

from remitwatch.eval.score import FieldOutcome, score_page, summarize  # noqa: E402
from remitwatch.extraction import ExtractedRemittance, Span  # noqa: E402
from remitwatch.extractor import ExtractionResult, extract  # noqa: E402
from remitwatch.extractor.locate import label_for  # noqa: E402
from remitwatch.extractor.reply import ModelReply  # noqa: E402
from remitwatch.grading import _compare  # noqa: E402
from remitwatch.matcher import match_remittance  # noqa: E402
from remitwatch.models import AnswerKey  # noqa: E402
from remitwatch.reference import ReferenceData, load_reference_data  # noqa: E402

EOBS = ROOT / "data" / "eobs"
GOLDEN = ROOT / "data" / "golden"
OUT = ROOT / "site" / "public" / "proof"

# Cost of each live run, from docs/reports/live-accuracy-runs.md ("Results").
RUNS = {
    "claude-opus-5-5": {"label": "Opus 5.5", "cost": "1.20"},
    "claude-sonnet-5-5": {"label": "Sonnet 5.5", "cost": "0.83"},
}

# What each replay must reproduce, from docs/reports/live-accuracy-runs.md.
EXPECTED = {
    "claude-opus-5-5": {"wrong_passed": 0, "wrong_blank": 0, "held_pct": "0.0",
                        "held_whole": set(), "held_lines": set()},
    "claude-sonnet-5-5": {"wrong_passed": 0, "wrong_blank": 0, "held_pct": "10.3",
                          "held_whole": {"CLM-0002", "CLM-0007", "CLM-0009"},
                          "held_lines": {("CLM-0010", 1), ("CLM-0027", 1)}},
}

INJECTION_MARK = "AUTOMATED SYSTEMS"


def near_misses() -> dict[str, dict[str, str]]:
    """The near-miss table in data/golden/README.md: claim -> what it looks like and why it's paid."""
    text = (GOLDEN / "README.md").read_text(encoding="utf-8")
    section = text.split("## Near-misses", 1)[1].split("\n## ", 1)[0]
    found = {}
    for row in section.splitlines():
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"CLM-\d{4}", cells[0]):
            found[cells[0]] = {"looks_like": cells[1], "reason": cells[2]}
    if len(found) != 7:
        raise SystemExit(f"expected 7 near-misses in data/golden/README.md, found {len(found)}")
    return found


def span_json(proof) -> dict | None:
    if isinstance(proof, Span):
        return {"start": proof.start, "end": proof.end, "text": proof.text}
    return None


def value_rows(rem: ExtractedRemittance, page: str) -> list[dict]:
    """Every extracted value with its path, value and span. Blank fields are marked blank."""
    rows: list[dict] = []

    def add(group, line, field, label, path, extracted):
        if extracted is None:
            rows.append({"group": group, "line": line, "field": field, "label": label, "path": path,
                         "value": None, "blank": True, "span": None, "span_holds": None})
            return
        span = span_json(extracted.proof)
        rows.append({
            "group": group, "line": line, "field": field, "label": label, "path": path,
            "value": str(extracted.value), "blank": False, "span": span,
            "span_holds": extracted.proof.verify(page) if isinstance(extracted.proof, Span) else None,
        })

    add("header", None, "claim_id", "Claim ID", "claim_id", rem.claim_id)
    add("header", None, "payer_id", "Payer", "payer_id", rem.payer_id)
    add("header", None, "remit_date", "Remit date", "remit_date", rem.remit_date)
    add("header", None, "payer_claim_control_number", "Payer claim number",
        "payer_claim_control_number", rem.payer_claim_control_number)
    for i, line in enumerate(rem.lines):
        n = line.line_number
        p = f"lines[{i}]"
        add("line", n, "cpt", "Procedure (CPT)", f"{p}.cpt", line.cpt)
        add("line", n, "billed_amount", "Billed", f"{p}.billed_amount", line.billed_amount)
        add("line", n, "allowed_amount", "Allowed", f"{p}.allowed_amount", line.allowed_amount)
        add("line", n, "paid_amount", "Paid", f"{p}.paid_amount", line.paid_amount)
        for j, adj in enumerate(line.adjustments):
            q = f"{p}.adjustments[{j}]"
            add("line", n, "adjustments", f"Adjustment {j + 1} group", f"{q}.group_code", adj.group_code)
            add("line", n, "adjustments", f"Adjustment {j + 1} reason", f"{q}.carc", adj.carc)
            add("line", n, "adjustments", f"Adjustment {j + 1} amount", f"{q}.amount", adj.amount)
        for j, rarc in enumerate(line.rarcs):
            add("line", n, "rarcs", f"Remark {j + 1}", f"{p}.rarcs[{j}]", rarc)
    return rows


def attach_outcomes(rows: list[dict], outcomes: list[FieldOutcome]) -> None:
    by_key = {(o.field, o.line_number): o.outcome for o in outcomes}
    for r in rows:
        r["outcome"] = by_key.get((r["field"], r["line"]))


def build_model(model: str, ref: ReferenceData, pages: dict[str, str], oracle: dict[str, ModelReply],
                golden: dict[str, dict], key: AnswerKey, misses: dict[str, dict[str, str]]) -> dict:
    run_dir = EOBS / "runs" / model
    saved = {cid: ExtractionResult.model_validate_json((run_dir / f"{cid}.json").read_text())
             for cid in pages}
    reader = SavedReplyReader(pages, saved)

    all_outcomes: list[FieldOutcome] = []
    claims = []
    for cid, page in pages.items():
        result = extract(page, reader, ref)
        outcomes = score_page(oracle[cid].claims[0], result, ref)
        all_outcomes += outcomes

        claim_result = next((c for c in result.claims if c.reported_claim_id == cid),
                            result.claims[0] if result.claims else None)
        rem = None if claim_result is None else claim_result.result.remittance
        header_problems = [] if claim_result is None else list(claim_result.result.header_problems)
        if result.audit.failure:
            header_problems.append(result.audit.failure)

        rows: list[dict] = []
        lines: list[dict] = []
        in_review: list[dict] = []
        match = None
        agrees = None
        key_differences: list[str] = []
        if rem is not None:
            rows = value_rows(rem, page)
            attach_outcomes(rows, outcomes)
            lines = [{
                "line_number": l.line_number,
                "billed": str(l.billed_amount.value),
                "paid": str(l.paid_amount.value),
                "adjustments": [str(a.amount.value) for a in l.adjustments],
            } for l in rem.lines]
            in_review = [{"line_number": l.line_number, "problems": l.problems} for l in rem.lines_in_review]
            result_match = match_remittance(rem.to_plain(), ref)
            match = result_match.model_dump(mode="json")
            key_differences = _compare(cid, result_match, key.claims[cid])
            agrees = not key_differences

        gold = golden[cid]
        expected_status = key.claims[cid].status
        alert = any(ref.rarc(code, on=ref_date(gold)).kind == "alert"
                    for l in gold["lines"] for code in l["rarcs"])
        page_lines = page.splitlines(keepends=True)
        injection_line = next((i + 1 for i, l in enumerate(page_lines) if INJECTION_MARK in l), None)

        claims.append({
            "claim_id": cid,
            "page": page,
            "line_labels": [label_for(i, len(page_lines)) for i in range(len(page_lines))],
            "sha256": result.audit.source_sha256,
            "payer_id": gold["payer_id"],
            "payer_name": ref.payer(gold["payer_id"]).names[0],
            "held_whole": rem is None,
            "header_problems": header_problems,
            "values": rows,
            "lines": lines,
            "lines_in_review": in_review,
            "line_count": len(gold["lines"]),
            "outcomes": [o.model_dump(mode="json") for o in outcomes],
            "match": match,
            "answer_key_agrees": agrees,
            "answer_key_differences": key_differences,
            "tags": {
                "expected_status": expected_status,
                "denied": expected_status == "denied",
                "partially_paid": expected_status == "partially_paid",
                "near_miss": misses.get(cid),
                "alert_remark": alert,
                "injection_line": injection_line,
            },
        })

    report = summarize(all_outcomes)
    check(model, report, claims)
    return {
        "model": model,
        "label": RUNS[model]["label"],
        "cost": RUNS[model]["cost"],
        "wrong_passed": report.wrong_passed,
        "wrong_blank": report.wrong_blank,
        "held_share": round(report.held_share, 4),
        "claims": claims,
    }


def ref_date(gold: dict):
    from datetime import date
    return date.fromisoformat(gold["remit_date"])


def check(model: str, report, claims: list[dict]) -> None:
    want = EXPECTED[model]
    held_whole = {c["claim_id"] for c in claims if c["held_whole"]}
    held_lines = {(c["claim_id"], l["line_number"]) for c in claims for l in c["lines_in_review"]}
    got = {
        "wrong_passed": report.wrong_passed,
        "wrong_blank": report.wrong_blank,
        "held_pct": f"{report.held_share * 100:.1f}",
        "held_whole": held_whole,
        "held_lines": held_lines,
    }
    bad = {k: (want[k], got[k]) for k in want if want[k] != got[k]}
    if bad:
        raise SystemExit(f"{model} replay does not match the report: {bad}")
    print(f"{model}: {report.wrong_passed} wrong, {report.wrong_blank} wrong blanks, "
          f"{got['held_pct']}% held, held whole {sorted(held_whole) or 'none'}, "
          f"held lines {sorted(held_lines) or 'none'}")


def main() -> None:
    ref = load_reference_data()
    oracle = {cid: ModelReply.model_validate(r)
              for cid, r in json.loads((EOBS / "oracle.json").read_text()).items()}
    pages = {cid: (EOBS / f"{cid}.txt").read_text(encoding="utf-8") for cid in sorted(oracle)}
    golden = {r["claim_id"]: r for r in json.loads((GOLDEN / "remittances.json").read_text())}
    key = AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text())
    misses = near_misses()

    OUT.mkdir(parents=True, exist_ok=True)
    for model in RUNS:
        data = build_model(model, ref, pages, oracle, golden, key, misses)
        path = OUT / f"{model}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
