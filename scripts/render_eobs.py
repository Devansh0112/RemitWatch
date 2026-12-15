"""Render one remittance page per golden claim, plus the oracle replies.

Reads data/golden, never writes to it. Output is deterministic:
  data/eobs/CLM-XXXX.txt   the page text
  data/eobs/oracle.json    {claim_id: oracle reply}
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from remitwatch.eval.render import render_all

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--golden-dir", type=Path, default=ROOT / "data" / "golden")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data" / "eobs")
    args = parser.parse_args()
    pages = render_all(args.golden_dir)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for cid, (text, _) in pages.items():
        (args.out_dir / f"{cid}.txt").write_text(text, encoding="utf-8")
    oracle = {cid: reply.model_dump(mode="json") for cid, (_, reply) in pages.items()}
    (args.out_dir / "oracle.json").write_text(
        json.dumps(oracle, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(pages)} pages to {args.out_dir}")


if __name__ == "__main__":
    main()
