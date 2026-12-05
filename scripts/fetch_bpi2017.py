"""Download the BPI Challenge 2017 log and build the CSV extracts.

    python scripts/fetch_bpi2017.py            # download (if needed) and extract
    python scripts/fetch_bpi2017.py --skip-download

Outputs
  data/raw/BPI_Challenge_2017.xes.gz           original file, about 30 MB, not committed
  data/raw/bpi2017_application_events.csv      every application-status event, not committed
  data/extract/bpi2017_sample.csv              the cases whose number is divisible by 50, committed
  data/extract/bpi2017_manifest.json           source, checksum, retrieval date and row counts, committed

Source: https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b
Licence: 4TU General Terms of Use, https://doi.org/10.4121/resource:terms_of_use
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from partner_followup.bpi import case_number, open_log, parse_xes, write_csv  # noqa: E402

DOI = "https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b"
URL = ("https://data.4tu.nl/file/34c3f44b-3101-4ea9-8281-e38905c68b8d/"
       "f3aec4f7-d52c-4217-82f4-57d719a8298c")
MD5 = "10b37a2f78e870d78406198403ff13d2"
LICENCE = "4TU General Terms of Use (https://doi.org/10.4121/resource:terms_of_use)"
SAMPLE_EVERY = 50

RAW = ROOT / "data" / "raw"
EXTRACT = ROOT / "data" / "extract"


def md5sum(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {URL}")
    tmp = target.with_suffix(".part")
    with urllib.request.urlopen(URL, timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(target)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-download", action="store_true", help="use the file already in data/raw")
    args = ap.parse_args(argv)

    xes = RAW / "BPI_Challenge_2017.xes.gz"
    if not xes.exists():
        if args.skip_download:
            print(f"{xes} is missing", file=sys.stderr)
            return 1
        download(xes)
    checksum = md5sum(xes)
    if checksum != MD5:
        print(f"checksum mismatch: got {checksum}, expected {MD5}", file=sys.stderr)
        return 1

    cases = 0
    all_events = []
    with open_log(xes) as stream:
        for events in parse_xes(stream):
            cases += 1
            all_events.extend(events)
    sample = [e for e in all_events if case_number(e.case_id) % SAMPLE_EVERY == 0]

    EXTRACT.mkdir(parents=True, exist_ok=True)
    full_rows = write_csv(all_events, RAW / "bpi2017_application_events.csv")
    sample_rows = write_csv(sample, EXTRACT / "bpi2017_sample.csv")
    manifest = {
        "source": DOI,
        "download_url": URL,
        "licence": LICENCE,
        "md5": checksum,
        "retrieved_on": date.today().isoformat(),
        "cases_in_log": cases,
        "application_events": full_rows,
        "sample_rule": f"case number divisible by {SAMPLE_EVERY}",
        "sample_cases": len({e.case_id for e in sample}),
        "sample_events": sample_rows,
    }
    (EXTRACT / "bpi2017_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
