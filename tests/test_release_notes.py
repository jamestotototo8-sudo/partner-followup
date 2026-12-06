"""docs/RELEASE_NOTES.md against the code, the committed results and the version.

Every figure the release notes quote is read back from the file or command it came
from: the replay tallies from results/*.json, the offer cancellations from
`bpi-stages --json`, and the demo daily-job counts from a fresh run. The version the
API reports must be the released one.
"""

import json
import re
import tomllib
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import partner_followup
from partner_followup import daily_job
from partner_followup.api import create_app
from partner_followup.cli import DEMO_FOLDER, main

ROOT = Path(__file__).resolve().parents[1]
NOTES = (ROOT / "docs" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
FLAT = " ".join(NOTES.split())
FULL_LOG = ROOT / "data" / "raw" / "bpi2017_application_events.csv"


def closer(name: str) -> dict:
    data = json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))
    return data["summary"]["cutoffs_closer"], data["applications"]


def test_title_and_date_match_the_version_and_changelog():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = pyproject["project"]["version"]
    assert version == partner_followup.__version__ == "1.0.0"
    assert NOTES.startswith(f"# partner-followup {version} release notes\n")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    date = re.search(rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})$",
                     changelog, re.M).group(1)
    assert f"Released {date}." in NOTES


def test_api_reports_the_released_version(tmp_path):
    client = TestClient(create_app(tmp_path / "empty.db"))
    assert client.get("/openapi.json").json()["info"]["version"] == "1.0.0"


def test_every_roadmap_item_is_done():
    roadmap = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    items = re.findall(r"^(\d+)\. (.+(?:\n {3,}.+)*)", roadmap, re.M)
    assert [int(n) for n, _ in items] == list(range(1, 21))
    assert all("(done" in " ".join(text.split()) for _, text in items)
    assert "all twenty items are done" in FLAT


def test_replay_tallies_match_the_committed_results():
    full, full_apps = closer("replay_full")
    sample, sample_apps = closer("replay_sample")
    assert (full_apps, sample_apps) == (31509, 651)
    assert (f"| Full log, 31,509 applications | `python scripts/replay.py --events "
            f"data/raw/bpi2017_application_events.csv --name replay_full` | "
            f"{full['conversion']['adjusted_closer']} / {full['conversion']['naive_closer']} | "
            f"{full['time_in_stage']['adjusted_closer']} / "
            f"{full['time_in_stage']['naive_closer']} / {full['time_in_stage']['tie']} |") in NOTES
    assert (f"| Committed sample, 651 applications | `python scripts/replay.py` | "
            f"{sample['conversion']['adjusted_closer']} / {sample['conversion']['naive_closer']} "
            f"({sample['conversion']['not_compared']} cutoff not compared) | "
            f"{sample['time_in_stage']['adjusted_closer']} / "
            f"{sample['time_in_stage']['naive_closer']} / {sample['time_in_stage']['tie']} |") in NOTES
    assert full["conversion"]["cutoffs"] == sample["conversion"]["cutoffs"] == 12


def _cancellations(capsys, *extra) -> dict:
    assert main(["bpi-stages", "--json", *extra]) == 0
    return json.loads(capsys.readouterr().out)["offer_cancellations"]


def test_sample_offer_cancellations_match_bpi_stages(capsys):
    c = _cancellations(capsys)
    assert (c["with_that_gap"], c["cancelled_from_offer"], c["most_common_days"]) == (139, 182, 31)
    assert "139 of 182 on the sample were cancelled exactly 31 days after the offer" in FLAT


@pytest.mark.skipif(not FULL_LOG.exists(), reason="needs scripts/fetch_bpi2017.py to have run")
def test_full_log_offer_cancellations_match_bpi_stages(capsys):
    c = _cancellations(capsys, "--events", str(FULL_LOG))
    assert (c["with_that_gap"], c["cancelled_from_offer"]) == (7124, 9307)
    assert "7,124 of 9,307 on the full log" in FLAT


def test_demo_daily_job_counts_match_a_fresh_run(tmp_path):
    result = daily_job.run(DEMO_FOLDER, tmp_path / "runs", date(2026, 12, 4))
    loaded = {c.source: (c.loaded, c.rejected) for c in result.checks}
    assert loaded == {"partners.csv": (12, 0), "stages.csv": (46, 0), "contacts.csv": (25, 0)}
    assert result.followups == 8
    assert ("12 partners, 46 stage moves and 25 contacts loaded with none rejected, "
            "8 follow-ups due") in FLAT


def test_how_this_was_built_is_still_in_the_readme():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "\n## How this was built\n" in readme
    assert "Built by Kishore Balaji with AI-assisted coding tools." in readme
    assert "reviewed, ran and can" in readme


def test_docs_agree_on_the_released_version():
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    how = " ".join((ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    roadmap = " ".join((ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8").split())
    version = partner_followup.__version__
    assert (f"Status: version {version}, released 2026-12-06 (release notes in "
            "[docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md))") in readme
    assert f"**{version}, 6 December 2026** is the release" in how
    assert f"shipped as version {version} on 2026-12-06" in roadmap
    # Nothing still describes the project as before its release.
    for text in (readme, how, roadmap):
        assert "v0.1.0" not in text
        assert "plans that release" not in text
        assert "The next part of the project" not in text
