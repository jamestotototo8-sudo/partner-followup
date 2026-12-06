"""The replay benchmark: a six-application log worked by hand, the rule that no
event after the cutoff reaches the estimates, and the run on the committed sample."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from partner_followup import bpi_stages, replay
from partner_followup.bpi import Event, load_events
from partner_followup.bpi_stages import map_cases

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "extract" / "bpi2017_sample.csv"
CUTOFF = date(2016, 1, 31)


def app(n: int, *rows: tuple[str, str]) -> list[Event]:
    return [Event(f"Application_{n}", i, act, f"2016-{d}T09:00:00Z")
            for i, (act, d) in enumerate(rows, start=1)]


# Six applications. Dates are 2016 month-day. With the cutoff at the end of 31 January:
#   A (1) whole story visible: won 25 Jan
#   B (2) offer sent 10 Jan, cancelled 10 Feb (hidden)
#   C (3) offer sent 25 Jan, validating 20 Feb and won 21 Feb (hidden)
#   D (4) created 28 Jan, everything else in February (hidden)
#   E (5) starts 5 Feb: invisible at the cutoff
#   F (6) whole story visible: won 8 Jan
LOG = (
    app(1, ("A_Create Application", "01-01"), ("A_Accepted", "01-02"), ("A_Complete", "01-05"),
        ("A_Validating", "01-20"), ("A_Pending", "01-25"))
    + app(2, ("A_Create Application", "01-03"), ("A_Accepted", "01-03"), ("A_Complete", "01-10"),
          ("A_Cancelled", "02-10"))
    + app(3, ("A_Create Application", "01-10"), ("A_Accepted", "01-11"), ("A_Complete", "01-25"),
          ("A_Validating", "02-20"), ("A_Pending", "02-21"))
    + app(4, ("A_Create Application", "01-28"), ("A_Accepted", "02-02"), ("A_Complete", "02-03"),
          ("A_Cancelled", "02-04"))
    + app(5, ("A_Create Application", "02-05"), ("A_Accepted", "02-06"), ("A_Denied", "02-07"))
    + app(6, ("A_Create Application", "01-02"), ("A_Accepted", "01-02"), ("A_Complete", "01-03"),
          ("A_Validating", "01-07"), ("A_Pending", "01-08"))
)


def rows_by_metric(rows):
    return {r["metric"]: r for r in rows}


@pytest.fixture(scope="module")
def scored():
    v = replay.visible_estimates(LOG, CUTOFF, window_days=10)
    return v, rows_by_metric(replay.score(v, replay.Outcomes(map_cases(LOG))))


def test_what_is_visible_at_the_cutoff(scored):
    v, _ = scored
    # A 5 + B 3 + C 3 + D 1 + F 5 events; E has none yet
    assert (v.events, v.cases) == (17, 5)


def test_conversion_worked_by_hand(scored):
    _, r = scored
    # created -> accepted. Entered created by 31 Jan: A B C D F. Accepted by then: A B C F (D on 2 Feb).
    # naive 4/5. Later: all five accepted, 5/5. Matured (window 10: created on or before 21 Jan):
    # A B C F, each accepted within 0 or 1 day: 4/4. Errors 20 and 0 points.
    c = r["created -> accepted"]
    assert (c["cohort"], c["naive"], c["adjusted"], c["later"]) == (5, 0.8, 1.0, 1.0)
    assert (c["naive_error"], c["adjusted_error"], c["closer"]) == (20.0, 0.0, "adjusted")
    # accepted -> offer_sent. A B C F all offered by 25 Jan: naive 4/4, later 4/4.
    # Matured: all four; within 10 days A (3), B (7), F (1) but not C (14): 3/4. Naive closer.
    c = r["accepted -> offer_sent"]
    assert (c["naive"], c["adjusted"], c["later"]) == (1.0, 0.75, 1.0)
    assert (c["naive_error"], c["adjusted_error"], c["closer"]) == (0.0, 25.0, "naive")
    # offer_sent -> validating. A B C F sent; validating by 31 Jan: A, F. Naive 2/4.
    # Later: A, C, F (C on 20 Feb), 3/4. Matured (offer on or before 21 Jan): A B F;
    # within 10 days only F (4 days; A took 15): 1/3. Errors 25 and 41.67 points.
    c = r["offer_sent -> validating"]
    assert (c["naive"], c["later"]) == (0.5, 0.75)
    assert c["adjusted"] == pytest.approx(1 / 3)
    assert c["naive_error"] == 25.0
    assert c["adjusted_error"] == pytest.approx(41.666666667)
    assert c["closer"] == "naive"
    # validating -> won. A (20 Jan) and F (7 Jan), both won within 5 days: all three figures 1.
    c = r["validating -> won"]
    assert (c["naive"], c["adjusted"], c["later"], c["closer"]) == (1.0, 1.0, 1.0, "tie")


def test_time_in_stage_worked_by_hand(scored):
    _, r = scored
    # created: A 1, B 0, C 1, F 0 finished; D open 3 days at the cutoff.
    # naive median of 0 0 1 1 = 0.5. KM: day 0, 2 of 5 leave, S = 3/5; day 1, 2 of 3 leave,
    # S = 1/5, so 1. Later: D's stay is 28 Jan to 2 Feb, 5 days; median of 0 0 1 1 5 = 1.
    t = r["created"]
    assert (t["cohort"], t["naive"], t["adjusted"], t["later"]) == (5, 0.5, 1.0, 1.0)
    assert (t["naive_error"], t["adjusted_error"], t["closer"]) == (0.5, 0.0, "adjusted")
    # accepted: 3, 7, 14, 1, all finished by the cutoff: every figure is 5 (mean of 3 and 7).
    t = r["accepted"]
    assert (t["naive"], t["adjusted"], t["later"], t["closer"]) == (5.0, 5.0, 5.0, "tie")
    # offer_sent: F 4 and A 15 finished; C open 6 days and B open 21 days at the cutoff.
    # naive median of 4 15 = 9.5. KM: day 4, 1 of 4 leaves, S = 3/4; day 6 C censored;
    # day 15, 1 of 2 leaves, S = 3/8: median 15.
    # Later: C 25 Jan to 20 Feb = 26, B 10 Jan to 10 Feb = 31; median of 4 15 26 31 = 20.5.
    # Errors 11 and 5.5 days.
    t = r["offer_sent"]
    assert (t["cohort"], t["open_at_log_end"]) == (4, 0)
    assert (t["naive"], t["adjusted"], t["later"]) == (9.5, 15.0, 20.5)
    assert (t["naive_error"], t["adjusted_error"], t["closer"]) == (11.0, 5.5, "adjusted")
    # validating: F 1 and A 5, both finished: 3 every way. C's stay starts after the cutoff.
    t = r["validating"]
    assert (t["cohort"], t["naive"], t["adjusted"], t["later"]) == (2, 3.0, 3.0, 3.0)


def test_per_cutoff_summary_worked_by_hand(scored):
    _, r = scored
    s = replay.summarise(list(r.values()), [CUTOFF])
    c, t = s["per_cutoff"][0]["conversion"], s["per_cutoff"][0]["time_in_stage"]
    # conversion: naive (20 + 0 + 25 + 0) / 4 = 11.25; matured (0 + 25 + 41.67 + 0) / 4 = 16.67
    assert c["naive_mean_error"] == 11.25
    assert c["adjusted_mean_error"] == pytest.approx(16.666666667)
    assert c["closer"] == "naive"
    # time: naive (0.5 + 0 + 11 + 0) / 4 = 2.875; KM (0 + 0 + 5.5 + 0) / 4 = 1.375
    assert (t["naive_mean_error"], t["adjusted_mean_error"], t["closer"]) == (2.875, 1.375, "adjusted")
    assert s["cutoffs_closer"]["conversion"]["naive_closer"] == 1
    assert s["cutoffs_closer"]["time_in_stage"]["adjusted_closer"] == 1


def test_a_cutoff_with_no_matured_case_is_not_compared():
    v = replay.visible_estimates(LOG, date(2016, 1, 5), window_days=10)
    rows = replay.score(v, replay.Outcomes(map_cases(LOG)))
    s = replay.summarise(rows, [date(2016, 1, 5)])
    assert all(r["adjusted"] is None for r in rows if r["kind"] == "conversion")
    assert s["cutoffs_closer"]["conversion"]["not_compared"] == 1


# --- no event after the cutoff is used ---------------------------------------

def test_events_after_the_cutoff_cannot_change_the_estimates():
    # Rewrite every event after the cutoff into an activity that has no stage. If any of
    # them reached the stage mapping it would raise; the estimates must be unchanged.
    poisoned = [e if e.timestamp <= replay.cutoff_end(CUTOFF)
                else Event(e.case_id, e.seq, "A_Not_A_Status", e.timestamp) for e in LOG]
    poisoned.append(Event("Application_99", 1, "A_Not_A_Status", "2016-02-01T00:00:00Z"))
    clean = replay.visible_estimates(LOG, CUTOFF, 10)
    assert replay.visible_estimates(poisoned, CUTOFF, 10) == clean
    # one second after the cutoff is already the next day, and is hidden too
    late = LOG + [Event("Application_1", 99, "A_Not_A_Status", "2016-02-01T00:00:00Z")]
    assert replay.visible_estimates(late, CUTOFF, 10) == clean
    # but an event on the cutoff day itself, at 23:59:59, is visible
    with pytest.raises(ValueError, match="has no stage"):
        replay.visible_estimates(LOG + [Event("Application_1", 99, "A_Not_A_Status",
                                              "2016-01-31T23:59:59Z")], CUTOFF, 10)


def test_replay_on_the_sample_only_loads_events_up_to_each_cutoff(monkeypatch):
    seen = []
    real_load = bpi_stages.load_database

    def spy(cases, *a, **kw):
        cases = list(cases)
        seen.append(max(e.entered_at for c in cases for e in c.entries))
        return real_load(cases, *a, **kw)

    monkeypatch.setattr(replay, "load_database", spy)
    cutoffs = replay.month_ends(date(2016, 1, 1), date(2016, 12, 1))
    replay.run(load_events(SAMPLE), cutoffs, 30)
    assert len(seen) == 12
    for latest, d in zip(seen, cutoffs):
        assert latest <= replay.cutoff_end(d)
        assert latest[:7] == d.isoformat()[:7]   # and something from that month is used


def test_month_ends():
    assert replay.month_ends(date(2016, 1, 15), date(2016, 3, 1)) == [
        date(2016, 1, 31), date(2016, 2, 29), date(2016, 3, 31)]
    assert replay.month_ends(date(2016, 12, 1), date(2017, 1, 1)) == [
        date(2016, 12, 31), date(2017, 1, 31)]


# --- the committed sample ----------------------------------------------------

def test_script_on_the_sample_matches_the_committed_results(tmp_path):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "replay.py"), "--out", str(tmp_path)],
                         capture_output=True, text=True, check=True).stdout
    assert "conversion: adjusted closer at 11 of 12 cutoffs" in out
    result = json.loads((tmp_path / "replay_sample.json").read_text())
    committed = ROOT / "results"
    assert result == json.loads((committed / "replay_sample.json").read_text())
    assert (tmp_path / "replay_sample.md").read_text() == (committed / "replay_sample.md").read_text()
    assert result["applications"] == 651 and result["events"] == 4990
    totals = result["summary"]["cutoffs_closer"]
    assert totals["conversion"] == {"cutoffs": 12, "adjusted_closer": 11, "naive_closer": 0,
                                    "tie": 0, "not_compared": 1}
    assert totals["time_in_stage"] == {"cutoffs": 12, "adjusted_closer": 7, "naive_closer": 2,
                                       "tie": 3, "not_compared": 0}
    # every row has both errors when both estimates exist, and they are non-negative
    for r in result["rows"]:
        if r["closer"] is not None:
            assert r["naive_error"] >= 0 and r["adjusted_error"] >= 0


def test_script_refuses_a_zero_window(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "replay.py"), "--window", "0",
                        "--out", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode == 1 and "at least 1 day" in p.stderr
