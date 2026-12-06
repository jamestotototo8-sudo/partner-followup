"""The replay on the full BPI 2017 log: the committed results file is whole and
self-consistent, a few of its numbers are checked by hand, and the README quotes it
exactly.

The full extract (data/raw/bpi2017_application_events.csv) is not committed, so CI
checks the committed results file; the test that re-runs the replay only runs where
scripts/fetch_bpi2017.py has been run.
"""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from partner_followup import replay

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
FULL_EVENTS = ROOT / "data" / "raw" / "bpi2017_application_events.csv"
MANIFEST = ROOT / "data" / "extract" / "bpi2017_manifest.json"


@pytest.fixture(scope="module")
def full():
    return json.loads((RESULTS / "replay_full.json").read_text())


@pytest.fixture(scope="module")
def sample():
    return json.loads((RESULTS / "replay_sample.json").read_text())


def conversion_row(result, cutoff, step):
    return next(r for r in result["rows"]
                if r["cutoff"] == cutoff and r["kind"] == "conversion" and r["metric"] == step)


def test_full_result_covers_the_whole_log(full):
    manifest = json.loads(MANIFEST.read_text())
    assert full["source"] == "bpi2017_application_events.csv"
    assert full["applications"] == manifest["cases_in_log"] == 31509
    assert full["events"] == manifest["application_events"] == 239595
    assert full["window_days"] == 30
    assert full["cutoffs"] == [d.isoformat() for d in replay.month_ends(date(2016, 1, 1), date(2016, 12, 1))]
    # every application in the log was created in 2016, so all are visible on 31 December
    assert full["visible"][-1] == {"cutoff": "2016-12-31", "events": full["visible"][-1]["events"],
                                   "cases": 31509}
    cases = [v["cases"] for v in full["visible"]]
    assert cases == sorted(cases) and cases[0] == 2194


def test_full_summary_and_tables_follow_from_the_rows(full):
    cutoffs = [date.fromisoformat(d) for d in full["cutoffs"]]
    assert replay.summarise(full["rows"], cutoffs) == full["summary"]
    assert replay.markdown(full, full["source"]) == (RESULTS / "replay_full.md").read_text()


def test_full_totals(full):
    totals = full["summary"]["cutoffs_closer"]
    assert totals["conversion"] == {"cutoffs": 12, "adjusted_closer": 12, "naive_closer": 0,
                                    "tie": 0, "not_compared": 0}
    assert totals["time_in_stage"] == {"cutoffs": 12, "adjusted_closer": 9, "naive_closer": 0,
                                       "tie": 3, "not_compared": 0}


def test_validating_to_won_on_31_december_by_hand(full):
    # 21,298 applications had reached validating by 31 December 2016.
    # 16,666 of them were already won on that day (naive 78.25%);
    # 16,824 were won by the end of the log (later 78.99%).
    # Naive error = 158 / 21,298 = 0.742 points; the matured figure, 77.67%, is 1.32 off,
    # so on this step naive was closer.
    r = conversion_row(full, "2016-12-31", "validating -> won")
    assert r["cohort"] == 21298
    assert round(r["naive"] * 21298) == 16666
    assert round(r["later"] * 21298) == 16824
    assert r["naive_error"] == pytest.approx(158 / 21298 * 100, abs=1e-6)
    assert r["adjusted"] == pytest.approx(0.77672, abs=1e-5)
    assert r["adjusted_error"] == pytest.approx(1.3209, abs=1e-4)
    assert r["closer"] == "naive"


def test_first_cutoff_rests_on_one_step(full):
    # On 31 January 2016 only applications created on 1 January had been in `created`
    # for 30 days, so matured conversion exists for created -> accepted alone, and the
    # cutoff's verdict compares one step: naive 2,046 of 2,194 accepted (6.75 points
    # below the later 100%), matured 100%.
    first = full["summary"]["per_cutoff"][0]
    assert first["cutoff"] == "2016-01-31"
    assert first["conversion"]["compared"] == 1
    r = conversion_row(full, "2016-01-31", "created -> accepted")
    assert r["cohort"] == 2194 and round(r["naive"] * 2194) == 2046
    assert r["adjusted"] == r["later"] == 1.0
    assert r["naive_error"] == pytest.approx(148 / 2194 * 100, abs=1e-6)
    assert first["conversion"]["naive_mean_error"] == r["naive_error"]


@pytest.mark.skipif(not FULL_EVENTS.exists(), reason="run scripts/fetch_bpi2017.py first")
def test_script_on_the_full_log_matches_the_committed_results(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "replay.py"), "--events", str(FULL_EVENTS),
                    "--name", "replay_full", "--out", str(tmp_path)],
                   capture_output=True, text=True, check=True)
    assert json.loads((tmp_path / "replay_full.json").read_text()) == \
        json.loads((RESULTS / "replay_full.json").read_text())
    assert (tmp_path / "replay_full.md").read_text() == (RESULTS / "replay_full.md").read_text()


def readme_rows(prefix):
    lines = (ROOT / "README.md").read_text().splitlines()
    return [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith(prefix)]


@pytest.mark.parametrize("label, fixture", [("| Sample, 651 applications |", "sample"),
                                            ("| Full log, 31,509 applications |", "full")])
def test_readme_totals_match_the_results_files(label, fixture, request):
    totals = request.getfixturevalue(fixture)["summary"]["cutoffs_closer"]
    rows = readme_rows(label)
    assert len(rows) == 2
    for row, kind in zip(rows, replay.KINDS):
        t = totals[kind]
        assert row[2:] == [str(t["cutoffs"]), str(t["adjusted_closer"]), str(t["naive_closer"]),
                           str(t["tie"]), str(t["not_compared"])]


def test_readme_per_cutoff_table_is_the_results_table():
    md = (RESULTS / "replay_full.md").read_text().splitlines()
    start = md.index("## Mean absolute error per cutoff") + 2
    table = md[start:start + 14]
    assert table[0].startswith("| Cutoff |") and len(table) == 14
    assert "\n".join(table) in (ROOT / "README.md").read_text()


def test_readme_open_stays_at_the_last_cutoffs_match(full):
    # the README limitation quotes 5 open stays at 30 November and 33 at 31 December
    def open_stays(cutoff):
        return sum(r["open_at_log_end"] for r in full["rows"]
                   if r["cutoff"] == cutoff and r["kind"] == "time_in_stage")
    assert open_stays("2016-11-30") == 5
    assert open_stays("2016-12-31") == 33
    assert "5 stays at the 30 November cutoff\n  and 33 at the 31 December cutoff" in \
        (ROOT / "README.md").read_text()
