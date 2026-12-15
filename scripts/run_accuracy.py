"""Run the extractor over every rendered page and score it per field.

  --reader oracle            replay the oracle replies (no model, no cost)
  --reader claude            call the model; needs `ant auth login` or ANTHROPIC_API_KEY
  --replay DIR               re-run extraction on the raw model replies saved in DIR,
                             with the current code, without calling the model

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
from remitwatch.extractor.locate import label_lines
from remitwatch.extractor.readers import ClaudeReader, OracleReader, ReaderError
from remitwatch.extractor.reply import ModelReply
from remitwatch.reference import load_reference_data

ROOT = Path(__file__).resolve().parent.parent
EOBS = ROOT / "data" / "eobs"


class SavedReplyReader:
    """Replays the raw model reply saved for each page, so code changes can be re-scored for free."""

    def __init__(self, pages: dict[str, str], saved: dict[str, ExtractionResult]) -> None:
        self._by_page = {
            label_lines(pages[cid]): (r.audit.raw_reply, r.audit.model) for cid, r in saved.items()
        }

    def read(self, labeled_page: str) -> tuple[str, str]:
        raw, model = self._by_page[labeled_page]
        if raw is None:
            raise ReaderError("no reply was saved for this page")
        return raw, model or "unknown"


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
        saved = {cid: ExtractionResult.model_validate_json((args.replay / f"{cid}.json").read_text())
                 for cid in pages}
        reader = SavedReplyReader(pages, saved)
        results = {cid: extract(text, reader, ref) for cid, text in pages.items()}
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
