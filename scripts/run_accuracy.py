"""Run the extractor over every rendered page and score it per field.

  --reader oracle            replay the oracle replies (no model, no cost)
  --reader claude            call the model; needs `ant auth login` or ANTHROPIC_API_KEY
  --replay DIR               re-score saved results in DIR without calling anything

A claude run saves each ExtractionResult to data/eobs/runs/<model>/<claim>.json
and writes docs/reports/extraction-accuracy-<model>.md. A replay rewrites the
report from saved results.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from remitwatch.eval.score import format_report, score_page, summarize
from remitwatch.extractor import ExtractionResult, extract
from remitwatch.extractor.readers import ClaudeReader, OracleReader
from remitwatch.extractor.reply import ModelReply
from remitwatch.reference import load_reference_data

ROOT = Path(__file__).resolve().parent.parent
EOBS = ROOT / "data" / "eobs"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reader", choices=["oracle", "claude"], default="oracle")
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()

    ref = load_reference_data()
    oracle = {cid: ModelReply.model_validate(r) for cid, r in json.loads((EOBS / "oracle.json").read_text()).items()}
    pages = {cid: (EOBS / f"{cid}.txt").read_text(encoding="utf-8") for cid in sorted(oracle)}

    if args.replay:
        results = {cid: ExtractionResult.model_validate_json((args.replay / f"{cid}.json").read_text())
                   for cid in pages}
        label = args.replay.name
    else:
        reader = OracleReader(pages, oracle) if args.reader == "oracle" else ClaudeReader(model=args.model)
        label = "oracle" if args.reader == "oracle" else args.model
        out_dir = EOBS / "runs" / args.model
        results = {}
        for cid, text in pages.items():
            results[cid] = extract(text, reader, ref)
            if args.reader == "claude":
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / f"{cid}.json").write_text(results[cid].model_dump_json(indent=2) + "\n")
                print(f"{cid}: {'failed' if results[cid].audit.failure else 'ok'}", flush=True)

    outcomes = [o for cid in pages for o in score_page(oracle[cid].claims[0], results[cid], ref)]
    text = format_report(summarize(outcomes), model=label, run_date=date.today().isoformat())
    print(text)
    if args.replay or args.reader == "claude":
        report = ROOT / "docs" / "reports" / f"extraction-accuracy-{label}.md"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(text, encoding="utf-8")
        print(f"report written to {report}")


if __name__ == "__main__":
    main()
