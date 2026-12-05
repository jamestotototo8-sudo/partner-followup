"""Capture docs/followups_docs.png: the /docs page after running GET /followups.

Needs Playwright (`pip install playwright`) and Google Chrome, or run
`playwright install chromium` and pass --bundled. Seeds the invented demo data
into a temporary database, starts the API, clicks "Try it out" and "Execute"
in the interactive docs, then saves a screenshot of the response.
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, seconds: float = 20) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"server did not answer at {url}")


def main() -> int:
    from playwright.sync_api import sync_playwright

    ap = argparse.ArgumentParser()
    ap.add_argument("--bundled", action="store_true", help="use Playwright's own Chromium instead of Chrome")
    ap.add_argument("--as-of", default="2026-12-04")
    ap.add_argument("--out", default=str(ROOT / "docs" / "followups_docs.png"))
    args = ap.parse_args()

    port = free_port()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "demo.db"
        subprocess.run([sys.executable, "-m", "partner_followup", "seed", "--db", str(db)], check=True)
        server = subprocess.Popen([sys.executable, "-m", "partner_followup", "serve", "--db", str(db),
                                   "--port", str(port)])
        try:
            wait_for(f"http://127.0.0.1:{port}/openapi.json")
            with sync_playwright() as p:
                browser = p.chromium.launch(**({} if args.bundled else {"channel": "chrome"}))
                page = browser.new_page(viewport={"width": 1200, "height": 1500})
                page.goto(f"http://127.0.0.1:{port}/docs#/default/followups_followups_get")
                op = page.locator("#operations-default-followups_followups_get")
                op.locator("button.try-out__btn").click()
                op.locator("input[placeholder='as_of']").fill(args.as_of)
                op.locator("button.execute").click()
                op.locator(".responses-wrapper .highlight-code").first.wait_for()
                # keep the request and the live response; drop the generic schema below it
                top = op.bounding_box()
                live = op.locator(".live-responses-table").bounding_box()
                page.screenshot(path=args.out, full_page=True, clip={
                    "x": top["x"], "y": top["y"], "width": top["width"],
                    "height": live["y"] + live["height"] - top["y"] + 10})
                browser.close()
        finally:
            server.terminate()
            server.wait()
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
