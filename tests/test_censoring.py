"""Censoring-aware metrics checked against examples worked out by hand.

Example A: eight stays in one stage, four still open (censored).

    stay   days  finished?
    a      2     yes
    b      4     yes
    c      4     yes
    d      4     no    (open, seen for 4 days: a tie with b and c)
    e      6     no
    f      9     yes
    g      12    no
    h      15    no

    Kaplan-Meier table (survival = before * (1 - exits / at risk)):

    day  at risk  exits  censored  survival
    2    8        1      0         1 * 7/8           = 7/8   = 0.875
    4    7        2      1         7/8 * 5/7         = 5/8   = 0.625
    6    4        0      1         5/8 (no exit, no change)
    9    3        1      0         5/8 * 2/3         = 5/12  = 0.4167
    12   2        0      1         5/12
    15   1        0      1         5/12

    At day 4 the open stay d still counts at risk (7, not 6): it had not
    ended when b and c left. At risk at day 6 is 7 - 2 - 1 = 4.
    Median: survival first drops to 0.5 or below on day 9, so 9 days.
    The naive median over finished stays only (2, 4, 4, 9) is 4 days:
    dropping the four open stays, which are the long ones, halves it.

The ten-partner history from test_metrics, frozen on 2026-04-17 (its last
date). Open stays are censored at their length on that date:

    P9 identified from 03-06: 42 days    P8 responded from 04-09: 8 days
    P7 researched from 03-12: 36 days    P3 meeting from 04-02: 15 days
    P5 contacted from 03-18: 30 days     P10 proposal from 04-08: 9 days

    contacted  exits 3 3 7 7 9 12 21, censored 30; 8 at risk
               day 3: 8 at risk, 2 exits -> 6/8 = 0.75
               day 7: 6 at risk, 2 exits -> 0.75 * 4/6 = 0.5 exactly
               next exit day 9 -> median (7 + 9) / 2 = 8   (naive: 7)
    responded  exits 4 5 8 9 10, censored 8 (P8, same day as an exit)
               day 4: 6 at risk -> 5/6; day 5: 5 at risk -> 4/6;
               day 8: 4 at risk, 1 exit, 1 censored -> 4/6 * 3/4 = 0.5
               next exit day 9 -> median 8.5               (naive: 8)
    meeting    exits 7 9 14, censored 15
               day 7: 4 at risk -> 3/4; day 9: 3 at risk -> 1/2
               next exit 14 -> median 11.5                 (naive: 9)
    proposal   censored 9, exits 14 16
               day 9: 3 at risk, censored, no change; day 14: 2 at risk -> 1/2
               next exit 16 -> median 15                   (naive: 15)
    identified exits 2 3 3 3 6 6 7 7 8, censored 42
               day 2: 10 -> 9/10; day 3: 9, 3 exits -> 6/10; day 6: 6, 2 -> 4/10
               median 6                                    (naive: 6)
    researched exits 2 5 5 6 7 8 8, censored 36
               day 2: 8 -> 7/8; day 5: 7, 2 -> 5/8; day 6: 5, 1 -> 4/8 = 0.5
               next exit 7 -> median 6.5                   (naive: 6)
    parked     one exit at 24 -> survival 0 on day 24, median 24

Matured-cohort conversion, contacted -> responded, as of 2026-04-17 with a
14-day window: matured means first contacted on or before 04-03.
    first contacted: P1 03-09, P2 03-10, P10 03-11, P3 03-12, P4 03-16,
    P5 03-18, P6 03-19 (matured, 7) and P8 04-06 (too recent, left out).
    responded within 14 days: P1 (7 days), P2 (3), P10 (9), P3 (12), P6 (7);
    P4 was lost, P5 never replied -> 5 / 7. Naive: 6 / 8.
With a 30-day window, matured means contacted on or before 03-18: P1, P2,
P10, P3, P4, P5 = 6; responded within 30 days: P1, P2, P10, P3 -> 4 / 6.
"""

from datetime import date
from fractions import Fraction

import pytest

from partner_followup import censoring
from partner_followup.censoring import (
    Stay, km_time_in_stage, matured_conversion, median_days, survival_table,
)
from partner_followup.db import connect
from partner_followup.pipeline import move
from tests.test_metrics import HISTORY

APRIL_17 = date(2026, 4, 17)

EXAMPLE_A = [Stay(2, True), Stay(4, True), Stay(4, True), Stay(4, False),
             Stay(6, False), Stay(9, True), Stay(12, False), Stay(15, False)]


@pytest.fixture
def conn():
    conn = connect()
    for name, steps in HISTORY.items():
        pid = conn.execute(
            "INSERT INTO partners (partner_key, name, domain, category, created_on)"
            " VALUES (?, ?, ?, 'media', '2026-03-01')",
            (f"{name.lower()}.example", name, f"{name.lower()}.example"),
        ).lastrowid
        for stage, day in steps:
            reason = "test reason" if stage in ("lost", "parked") else None
            move(conn, pid, stage, f"2026-{day}", reason)
    conn.commit()
    return conn


def test_survival_table_matches_hand_worked_example():
    table = survival_table(EXAMPLE_A)
    assert [(r.day, r.at_risk, r.exits, r.censored, r.survival) for r in table] == [
        (2, 8, 1, 0, Fraction(7, 8)),
        (4, 7, 2, 1, Fraction(5, 8)),
        (6, 4, 0, 1, Fraction(5, 8)),
        (9, 3, 1, 0, Fraction(5, 12)),
        (12, 2, 0, 1, Fraction(5, 12)),
        (15, 1, 0, 1, Fraction(5, 12)),
    ]
    assert median_days(table) == 9


def test_kaplan_meier_median_is_longer_than_the_naive_one():
    naive = sorted(s.days for s in EXAMPLE_A if s.finished)
    assert (naive[1] + naive[2]) / 2 == 4
    assert median_days(survival_table(EXAMPLE_A)) == 9


def test_all_censored_means_median_not_reached():
    table = survival_table([Stay(3, False), Stay(5, False), Stay(5, False)])
    assert [r.survival for r in table] == [1, 1]
    assert [r.at_risk for r in table] == [3, 2]
    assert median_days(table) is None


def test_empty_input_gives_empty_table_and_no_median():
    assert survival_table([]) == []
    assert median_days([]) is None


def test_survival_that_stops_above_half_gives_no_median():
    # 4 at risk: one exit on day 2 -> 3/4, then three stays still open
    table = survival_table([Stay(2, True), Stay(5, False), Stay(6, False), Stay(7, False)])
    assert table[-1].survival == Fraction(3, 4)
    assert median_days(table) is None


def test_ties_all_exiting_the_same_day():
    table = survival_table([Stay(5, True)] * 4)
    assert [(r.day, r.at_risk, r.exits, r.survival) for r in table] == [(5, 4, 4, 0)]
    assert median_days(table) == 5


def test_without_censoring_the_median_is_the_ordinary_median():
    # odd count: middle value; even count: mean of the two middle values
    assert median_days(survival_table([Stay(d, True) for d in (3, 1, 7, 9, 4)])) == 4
    assert median_days(survival_table([Stay(d, True) for d in (14, 16)])) == 15
    assert median_days(survival_table([Stay(d, True) for d in (3, 7, 7, 9)])) == 7


def test_exactly_half_with_no_later_exit_takes_that_day():
    # 4 at risk: exits on 3 and 5 bring survival to 1/2, the rest are censored
    table = survival_table([Stay(3, True), Stay(5, True), Stay(8, False), Stay(8, False)])
    assert table[1].survival == Fraction(1, 2)
    assert median_days(table) == 5


def test_negative_stay_is_refused():
    with pytest.raises(ValueError):
        survival_table([Stay(-1, True)])


def test_km_time_in_stage_on_ten_partner_history(conn):
    rows = {r["stage"]: r for r in km_time_in_stage(conn, APRIL_17)}
    expected = {  # stage: (stays, finished, censored, KM median)
        "identified": (10, 9, 1, 6),
        "researched": (8, 7, 1, 6.5),
        "contacted": (8, 7, 1, 8),
        "responded": (6, 5, 1, 8.5),
        "meeting": (4, 3, 1, 11.5),
        "proposal": (3, 2, 1, 15),
        "parked": (1, 1, 0, 24),
    }
    assert list(rows) == list(expected)
    for stage, (stays, finished, censored, median) in expected.items():
        r = rows[stage]
        assert (r["stays"], r["finished"], r["censored"]) == (stays, finished, censored), stage
        assert r["km_median_days"] == median, stage
    contacted = [(t["day"], t["at_risk"], t["exits"], t["censored"]) for t in rows["contacted"]["table"]]
    assert contacted == [(3, 8, 2, 0), (7, 6, 2, 0), (9, 4, 1, 0), (12, 3, 1, 0),
                         (21, 2, 1, 0), (30, 1, 0, 1)]
    responded = rows["responded"]["table"]
    assert (responded[2]["day"], responded[2]["at_risk"], responded[2]["exits"],
            responded[2]["censored"], responded[2]["survival"]) == (8, 4, 1, 1, 0.5)


def test_default_as_of_is_the_last_stage_date(conn):
    assert censoring.latest_date(conn) == APRIL_17
    assert km_time_in_stage(conn) == km_time_in_stage(conn, APRIL_17)
    assert matured_conversion(conn) == matured_conversion(conn, APRIL_17)


def test_freezing_at_an_earlier_date_ignores_later_events(conn):
    # On 03-20 P1, P2, P10 had left contacted (7, 3, 9 days); P3 03-12 (8 days),
    # P4 03-16 (4), P5 03-18 (2), P6 03-19 (1) were open. P8 had not arrived.
    rows = {r["stage"]: r for r in km_time_in_stage(conn, date(2026, 3, 20))}
    c = rows["contacted"]
    assert (c["stays"], c["finished"], c["censored"]) == (7, 3, 4)
    days = [(t["day"], t["exits"], t["censored"]) for t in c["table"]]
    assert days == [(1, 0, 1), (2, 0, 1), (3, 1, 0), (4, 0, 1), (7, 1, 0), (8, 0, 1), (9, 1, 0)]
    # at risk 7, 6, 5 -> 4/5; 3 -> 4/5*2/3 = 8/15; 1 -> 0: median 9
    assert c["km_median_days"] == 9
    assert rows["meeting"]["stays"] == 1  # only P1, entered 03-20, censored at 0 days


def test_matured_conversion_matches_hand_count(conn):
    rows = {(r["from_stage"], r["to_stage"]): r for r in matured_conversion(conn, APRIL_17, 14)}
    r = rows[("contacted", "responded")]
    assert (r["entered"], r["matured"], r["converted_in_window"]) == (8, 7, 5)
    assert r["conversion"] == pytest.approx(5 / 7)
    r30 = {(r["from_stage"], r["to_stage"]): r
           for r in matured_conversion(conn, APRIL_17, 30)}[("contacted", "responded")]
    assert (r30["matured"], r30["converted_in_window"]) == (6, 4)
    # identified: everyone entered by 03-06, all matured; researched within 14 days
    # by all but P8 (parked) and P9 (still identified) -> 8 / 10
    first = rows[("identified", "researched")]
    assert (first["entered"], first["matured"], first["converted_in_window"]) == (10, 10, 8)


def test_matured_cohort_can_be_empty(conn):
    rows = matured_conversion(conn, date(2026, 3, 10), 30)
    assert all(r["matured"] == 0 and r["conversion"] is None for r in rows)


def test_empty_database_gives_no_estimates():
    conn = connect()
    assert all(r["stays"] == 0 and r["km_median_days"] is None for r in km_time_in_stage(conn))
    assert all(r["conversion"] is None for r in matured_conversion(conn))


def test_window_must_be_positive(conn):
    with pytest.raises(ValueError):
        matured_conversion(conn, APRIL_17, 0)


def test_metrics_command_on_demo_data(tmp_path, capsys):
    """Invented demo data, as of 2026-12-04, 30-day window, worked by hand.

    Stays in contacted: Orbit 3, Northgate 3, Harborview 5, Pinecrest 7,
    Tidepool 11, Lumen 28 (to lost) finished; Summit from 11-25 (9 days),
    Quarry Street from 11-19 (15) and Kestrel from 11-04 (30) still open.
    Naive median over the six finished: (5 + 7) / 2 = 6.
    Kaplan-Meier: day 3, 9 at risk, 2 exits -> 7/9; day 5, 7 at risk -> 6/9;
    day 7, 6 at risk -> 5/9; day 9 Summit censored; day 11, 4 at risk ->
    5/9 * 3/4 = 5/12, below one half, so the median is 11 days.

    Matured contacted -> responded: first contacted on or before 11-04:
    Harborview, Northgate, Tidepool, Lumen, Orbit, Kestrel = 6. Responded
    within 30 days: Harborview, Northgate, Tidepool, Orbit = 4 (Lumen lost,
    Kestrel still open). 4 / 6, against the naive 5 / 9.
    """
    import json

    from partner_followup.cli import main

    db = str(tmp_path / "demo.db")
    assert main(["seed", "--db", db]) == 0
    capsys.readouterr()
    assert main(["metrics", "--db", db, "--as-of", "2026-12-04", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    aware = out["censoring_aware"]
    assert (aware["as_of"], aware["window_days"]) == ("2026-12-04", 30)
    km = next(r for r in aware["km_time_in_stage"] if r["stage"] == "contacted")
    assert (km["finished"], km["censored"], km["km_median_days"]) == (6, 3, 11)
    naive = next(r for r in out["time_in_stage"] if r["stage"] == "contacted")
    assert naive["median_days"] == 6
    step = next(r for r in aware["matured_conversion"] if r["from_stage"] == "contacted")
    assert (step["entered"], step["matured"], step["converted_in_window"]) == (9, 6, 4)
    assert main(["metrics", "--db", db, "--as-of", "2026-12-04"]) == 0
    text = capsys.readouterr().out
    assert "Kaplan-Meier time in stage as of 2026-12-04" in text
    assert "not reached" in text  # Brightline, parked and never back yet
    assert main(["metrics", "--db", db, "--window", "0"]) == 1
