"""Replay the mapped BPI 2017 log at past cutoffs and score naive against censoring-aware estimates.

    python scripts/replay.py                       # the committed sample, month ends of 2016
    python scripts/replay.py --events data/raw/bpi2017_application_events.csv --name replay_full
    python scripts/replay.py --window 45 --cutoffs 2016-03-31,2016-06-30

Writes <out>/<name>.json (every number) and <out>/<name>.md (the same as tables)
and prints the cutoff counts. The method is described in
src/partner_followup/replay.py and docs/HOW_IT_WORKS.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from partner_followup import censoring, replay  # noqa: E402
from partner_followup.bpi import load_events  # noqa: E402

SAMPLE = ROOT / "data" / "extract" / "bpi2017_sample.csv"
DEFAULT_CUTOFFS = replay.month_ends(date(2016, 1, 1), date(2016, 12, 1))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--events", default=str(SAMPLE),
                   help="application-event CSV (default: the committed sample)")
    p.add_argument("--window", type=int, default=censoring.DEFAULT_WINDOW_DAYS,
                   help="matured-cohort window in days (default 30)")
    p.add_argument("--cutoffs", help="comma-separated YYYY-MM-DD days (default: every month end of 2016)")
    p.add_argument("--out", default=str(ROOT / "results"), help="output folder (default: results/)")
    p.add_argument("--name", default="replay_sample", help="file name without extension")
    args = p.parse_args(argv)
    if args.window < 1:
        print("--window must be at least 1 day", file=sys.stderr)
        return 1
    cutoffs = ([date.fromisoformat(s.strip()) for s in args.cutoffs.split(",")]
               if args.cutoffs else DEFAULT_CUTOFFS)
    events = load_events(args.events)
    result = replay.run(events, cutoffs, args.window)
    source = Path(args.events).name
    result = {"source": source, **result}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.name}.json").write_text(json.dumps(result, indent=2) + "\n")
    (out / f"{args.name}.md").write_text(replay.markdown(result, source))
    for kind, t in result["summary"]["cutoffs_closer"].items():
        print(f"{kind}: adjusted closer at {t['adjusted_closer']} of {t['cutoffs']} cutoffs, "
              f"naive closer at {t['naive_closer']}, tie {t['tie']}, not compared {t['not_compared']}")
    print(f"wrote {out / (args.name + '.json')} and {out / (args.name + '.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
