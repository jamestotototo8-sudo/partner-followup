"""Capture docs/run_summary.png and docs/replay_table.png.

run_summary.png: runs the daily job with the same command line as
.github/workflows/daily.yml (demo data, report date 2026-12-04), takes the
markdown file it writes as the run summary, renders it to HTML and screenshots it.
replay_table.png: renders the first two tables of results/replay_full.md (the
committed full-log replay, written by scripts/replay.py) the same way.

Both are rendered on this machine, not captured from github.com; the strip at the
top of each image says so and names the command or file it came from. Needs
Playwright (`pip install playwright`) and Google Chrome, or run
`playwright install chromium` and pass --bundled.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-04"
REPLAY_FILE = ROOT / "results" / "replay_full.md"
# the replay file's sections that go into the picture, in file order
REPLAY_SECTIONS = ("Cutoffs where each estimate is closer", "Mean absolute error per cutoff")

CSS = """
body { margin: 0; background: #ffffff; color: #1f2328;
       font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }
.source { background: #f6f8fa; border-bottom: 1px solid #d0d7de; padding: 10px 24px;
          font-size: 12px; color: #59636e; }
.page { padding: 8px 24px 24px; }
h1 { font-size: 22px; border-bottom: 1px solid #d0d7de; padding-bottom: 6px; }
h2 { font-size: 17px; border-bottom: 1px solid #d0d7de; padding-bottom: 4px; margin-top: 22px; }
table { border-collapse: collapse; margin: 8px 0 12px; }
th, td { border: 1px solid #d0d7de; padding: 4px 10px; vertical-align: top; white-space: nowrap; }
td:last-child { white-space: normal; }
th { background: #f6f8fa; font-weight: 600; }
tr:nth-child(even) td { background: #f6f8fa; }
code { font: 12px ui-monospace, SFMono-Regular, Menlo, monospace;
       background: #eff1f3; padding: 1px 4px; border-radius: 4px; }
"""


def _inline(text: str) -> str:
    """Escape a line and turn `code` and **bold** into HTML."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def md_to_html(md: str) -> str:
    """Render the markdown subset the digest and replay files use.

    Headings (# and ##), paragraphs, pipe tables with a --- separator row and
    "- " bullet lists. Anything else is kept as an escaped paragraph, so nothing
    in the file is dropped from the picture.
    """
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif m := re.match(r"(#{1,6}) (.*)", line):
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
        elif line.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|[-| :]+\|", lines[i + 1].strip()):
            head = "".join(f"<th>{_inline(c)}</th>" for c in _cells(line))
            rows = []
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{_inline(lines[i][2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"#|\||- ", lines[i]):
                para.append(_inline(lines[i]))
                i += 1
            out.append(f"<p>{' '.join(para)}</p>")
    return "\n".join(out)


def page(source_note: str, md: str) -> str:
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
            f"<div class='source'>{_inline(source_note)}</div>"
            f"<div class='page'>{md_to_html(md)}</div></body></html>")


def daily_summary(as_of: str, workdir: Path) -> str:
    """Run the daily job as the workflow does and return the summary it wrote."""
    summary = workdir / "summary.md"
    subprocess.run([sys.executable, "-m", "partner_followup", "daily", "--as-of", as_of,
                    "--out", str(workdir / "runs"), "--summary", str(summary)], check=True, cwd=ROOT)
    return summary.read_text(encoding="utf-8")


def replay_excerpt(md: str, sections: tuple[str, ...] = REPLAY_SECTIONS) -> str:
    """The title, the note under it and the named ## sections of a replay results file."""
    parts = re.split(r"(?m)^(?=## )", md)
    keep = [parts[0]] + [p for p in parts[1:] if p[3:].splitlines()[0].strip() in sections]
    if len(keep) != len(sections) + 1:
        raise ValueError(f"replay file is missing one of the sections {sections}")
    return "".join(keep)


def summary_page(as_of: str, summary_md: str) -> str:
    note = (f"Run summary of the daily job, rendered locally from the file the workflow writes to "
            f"$GITHUB_STEP_SUMMARY: `python -m partner_followup daily --as-of {as_of} --out runs "
            f"--summary summary.md` (invented demo data)")
    return page(note, summary_md)


def replay_page(replay_md: str) -> str:
    note = ("Replay comparison, rendered locally from `results/replay_full.md` "
            "(written by `python scripts/replay.py --events data/raw/bpi2017_application_events.csv --name replay_full`; "
            "BPI 2017 loan applications, not partnership data)")
    return page(note, replay_excerpt(replay_md))


def shoot(browser, html_text: str, out: Path, width: int) -> None:
    pg = browser.new_page(viewport={"width": width, "height": 800})
    pg.set_content(html_text)
    pg.screenshot(path=str(out), full_page=True)
    pg.close()
    print(f"saved {out}")


def main() -> int:
    from playwright.sync_api import sync_playwright

    ap = argparse.ArgumentParser()
    ap.add_argument("--bundled", action="store_true", help="use Playwright's own Chromium instead of Chrome")
    ap.add_argument("--as-of", default=AS_OF)
    ap.add_argument("--out-dir", default=str(ROOT / "docs"))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)

    with tempfile.TemporaryDirectory() as tmp:
        summary_md = daily_summary(args.as_of, Path(tmp))
    replay_md = REPLAY_FILE.read_text(encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch(**({} if args.bundled else {"channel": "chrome"}))
        shoot(browser, summary_page(args.as_of, summary_md), out_dir / "run_summary.png", 1400)
        shoot(browser, replay_page(replay_md), out_dir / "replay_table.png", 1100)
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
