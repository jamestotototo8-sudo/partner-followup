"""Naive pipeline metrics on a ten-partner history worked out by hand.

The history (all dates 2026; March has 31 days):

    P1  identified 03-02, researched 03-04, contacted 03-09, responded 03-16,
        meeting 03-20, proposal 03-27, won 04-10
    P2  identified 03-02, researched 03-05, contacted 03-10, responded 03-13,
        meeting 03-23, proposal 04-01, lost 04-17
    P3  identified 03-03, researched 03-06, contacted 03-12, responded 03-24,
        meeting 04-02                                   (still in meeting)
    P4  identified 03-03, researched 03-09, contacted 03-16, lost 04-06
    P5  identified 03-04, researched 03-10, contacted 03-18 (still in contacted)
    P6  identified 03-04, researched 03-11, contacted 03-19, responded 03-26,
        lost 04-03
    P7  identified 03-05, researched 03-12               (still in researched)
    P8  identified 03-05, parked 03-13, contacted 04-06, responded 04-09
                                                        (still in responded)
    P9  identified 03-06                                 (still in identified)
    P10 identified 03-06, researched 03-09, contacted 03-11, responded 03-20,
        meeting 03-25, proposal 04-08                    (still in proposal)

Conversion = partners who ever entered the next stage / partners who ever
entered this one. Partners still in the stage count as not converted.

    identified -> researched  everyone but P8 (parked, reopened at contacted)
                              and P9 (open): 8 / 10 = 0.8
    researched -> contacted   entered: P1-P7, P10 = 8; moved on: all but P7 = 7
                              7 / 8 = 0.875
    contacted  -> responded   entered: P1-P6, P8, P10 = 8; moved on: P1, P2, P3,
                              P6, P8, P10 = 6;  6 / 8 = 0.75
    responded  -> meeting     entered 6; moved on: P1, P2, P3, P10 = 4;  4 / 6
    meeting    -> proposal    entered 4; moved on: P1, P2, P10 = 3;  3 / 4 = 0.75
    proposal   -> won         entered 3; moved on: P1 = 1;  1 / 3
    Still in each stage: exactly one partner per stage (P9, P7, P5, P8, P3, P10).

Time in stage = days from entering to the next stage event, finished stays only:

    identified  P1 2, P2 3, P3 3, P4 6, P5 6, P6 7, P7 7, P8 8, P10 3
                sorted 2 3 3 3 6 6 7 7 8 -> median 6 (5th of 9); mean 45 / 9 = 5
    researched  P1 5, P2 5, P3 6, P4 7, P5 8, P6 8, P10 2
                sorted 2 5 5 6 7 8 8 -> median 6 (4th of 7); mean 41 / 7
    contacted   P1 7, P2 3, P3 12, P4 21 (03-16 to 04-06), P6 7, P8 3, P10 9
                sorted 3 3 7 7 9 12 21 -> median 7; mean 62 / 7
    responded   P1 4, P2 10, P3 9 (03-24 to 04-02), P6 8 (03-26 to 04-03), P10 5
                sorted 4 5 8 9 10 -> median 8; mean 36 / 5 = 7.2
    meeting     P1 7, P2 9, P10 14 (03-25 to 04-08) -> median 9; mean 10
    proposal    P1 14 (03-27 to 04-10), P2 16 (04-01 to 04-17)
                -> median (14 + 16) / 2 = 15, an even count; mean 15
    parked      P8 24 (03-13 to 04-06) -> median 24

Response rate: partners with an outbound contact are P1-P6, P8, P10 = 8. Inbound
on or after the first outbound: P1, P2, P3, P4 (a "no thanks" before being marked
lost), P6, P8, P10 = 7. P5 wrote to us on 03-05, before our first email on
03-18, and has not replied since, so it is not a response. P7 wrote in but was
never written to, so it is not in the count at all. 7 / 8 = 0.875.
"""

import pytest

from partner_followup.db import connect
from partner_followup.metrics import conversion, report, response, time_in_stage
from partner_followup.pipeline import move

HISTORY = {
    "P1": [("identified", "03-02"), ("researched", "03-04"), ("contacted", "03-09"),
           ("responded", "03-16"), ("meeting", "03-20"), ("proposal", "03-27"), ("won", "04-10")],
    "P2": [("identified", "03-02"), ("researched", "03-05"), ("contacted", "03-10"),
           ("responded", "03-13"), ("meeting", "03-23"), ("proposal", "04-01"), ("lost", "04-17")],
    "P3": [("identified", "03-03"), ("researched", "03-06"), ("contacted", "03-12"),
           ("responded", "03-24"), ("meeting", "04-02")],
    "P4": [("identified", "03-03"), ("researched", "03-09"), ("contacted", "03-16"), ("lost", "04-06")],
    "P5": [("identified", "03-04"), ("researched", "03-10"), ("contacted", "03-18")],
    "P6": [("identified", "03-04"), ("researched", "03-11"), ("contacted", "03-19"),
           ("responded", "03-26"), ("lost", "04-03")],
    "P7": [("identified", "03-05"), ("researched", "03-12")],
    "P8": [("identified", "03-05"), ("parked", "03-13"), ("contacted", "04-06"), ("responded", "04-09")],
    "P9": [("identified", "03-06")],
    "P10": [("identified", "03-06"), ("researched", "03-09"), ("contacted", "03-11"),
            ("responded", "03-20"), ("meeting", "03-25"), ("proposal", "04-08")],
}

CONTACTS = [  # (partner, date, direction)
    ("P1", "03-09", "out"), ("P1", "03-16", "in"),
    ("P2", "03-10", "out"), ("P2", "03-13", "in"),
    ("P3", "03-12", "out"), ("P3", "03-24", "in"),
    ("P4", "03-16", "out"), ("P4", "04-06", "in"),
    ("P5", "03-05", "in"), ("P5", "03-18", "out"),
    ("P6", "03-19", "out"), ("P6", "03-26", "in"),
    ("P7", "03-07", "in"),
    ("P8", "04-06", "out"), ("P8", "04-09", "in"),
    ("P10", "03-11", "out"), ("P10", "03-20", "in"),
]


@pytest.fixture
def conn():
    conn = connect()
    ids = {}
    for name in HISTORY:
        ids[name] = conn.execute(
            "INSERT INTO partners (partner_key, name, domain, category, created_on)"
            " VALUES (?, ?, ?, 'media', '2026-03-01')",
            (f"{name.lower()}.example", name, f"{name.lower()}.example"),
        ).lastrowid
    for name, steps in HISTORY.items():
        for stage, day in steps:
            reason = "test reason" if stage in ("lost", "parked") else None
            move(conn, ids[name], stage, f"2026-{day}", reason)
    for name, day, direction in CONTACTS:
        conn.execute(
            "INSERT INTO contacts (partner_id, contacted_on, channel, direction, summary)"
            " VALUES (?, ?, 'email', ?, '')",
            (ids[name], f"2026-{day}", direction),
        )
    conn.commit()
    return conn


def test_conversion_matches_hand_count(conn):
    rows = {(r["from_stage"], r["to_stage"]): r for r in conversion(conn)}
    expected = {
        ("identified", "researched"): (10, 8),
        ("researched", "contacted"): (8, 7),
        ("contacted", "responded"): (8, 6),
        ("responded", "meeting"): (6, 4),
        ("meeting", "proposal"): (4, 3),
        ("proposal", "won"): (3, 1),
    }
    assert list(rows) == list(expected)  # main-line order
    for step, (entered, moved_on) in expected.items():
        r = rows[step]
        assert (r["entered"], r["moved_on"]) == (entered, moved_on), step
        assert r["conversion"] == pytest.approx(moved_on / entered), step
        assert r["still_in_stage"] == 1, step
    assert rows[("identified", "researched")]["conversion"] == pytest.approx(0.8)
    assert rows[("contacted", "responded")]["conversion"] == pytest.approx(0.75)
    assert rows[("proposal", "won")]["conversion"] == pytest.approx(1 / 3)


def test_median_time_in_stage_matches_hand_count(conn):
    rows = {r["stage"]: r for r in time_in_stage(conn)}
    expected = {  # stage: (finished stays, still open, median, mean)
        "identified": (9, 1, 6, 5),
        "researched": (7, 1, 6, 41 / 7),
        "contacted": (7, 1, 7, 62 / 7),
        "responded": (5, 1, 8, 7.2),
        "meeting": (3, 1, 9, 10),
        "proposal": (2, 1, 15, 15),
        "parked": (1, 0, 24, 24),
    }
    assert list(rows) == list(expected)
    for stage, (finished, still_open, median, mean) in expected.items():
        r = rows[stage]
        assert (r["finished_spells"], r["still_open"]) == (finished, still_open), stage
        assert r["median_days"] == pytest.approx(median), stage
        assert r["mean_days"] == pytest.approx(mean), stage


def test_response_rate_matches_hand_count(conn):
    assert response(conn) == {
        "contacted_partners": 8,
        "responded_partners": 7,
        "response_rate": pytest.approx(0.875),
    }


def test_spells_use_the_next_event_as_the_exit(conn):
    p8 = conn.execute("SELECT id FROM partners WHERE name = 'P8'").fetchone()["id"]
    spells = [tuple(r) for r in conn.execute(
        "SELECT stage, entered_on, left_on, next_stage FROM stage_spells"
        " WHERE partner_id = ? ORDER BY entered_on", (p8,))]
    assert spells == [
        ("identified", "2026-03-05", "2026-03-13", "parked"),
        ("parked", "2026-03-13", "2026-04-06", "contacted"),
        ("contacted", "2026-04-06", "2026-04-09", "responded"),
        ("responded", "2026-04-09", None, None),
    ]


def test_same_day_moves_follow_insertion_order():
    conn = connect()
    pid = conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, created_on)"
        " VALUES ('q.example', 'Q', 'q.example', 'media', '2026-03-01')"
    ).lastrowid
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "researched", "2026-03-02")
    move(conn, pid, "contacted", "2026-03-04")
    rows = {r["stage"]: r for r in time_in_stage(conn)}
    assert rows["identified"]["median_days"] == 0
    assert rows["researched"]["median_days"] == 2
    assert rows["contacted"]["still_open"] == 1


def test_empty_database_gives_no_rates_instead_of_dividing_by_zero():
    conn = connect()
    assert all(r["entered"] == 0 and r["conversion"] is None for r in conversion(conn))
    assert all(r["finished_spells"] == 0 and r["median_days"] is None for r in time_in_stage(conn))
    assert response(conn) == {"contacted_partners": 0, "responded_partners": 0, "response_rate": None}


def test_report_prints_the_hand_counted_figures(conn):
    text = report(conn)
    assert "contacted -> responded" in text and "75.0%" in text
    assert "Response rate: 7 of 8 partners written to replied (87.5%)" in text


def test_views_survive_reopening_a_file_database(tmp_path):
    path = tmp_path / "m.db"
    connect(path).close()
    conn = connect(path)  # views are dropped and created again without error
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'")}
    assert names == {"stage_spells", "stage_conversion", "stage_time", "response_rate"}


def test_cli_on_the_invented_demo_data(tmp_path, capsys):
    """Hand count from data/demo/contacts.csv and stages.csv.

    Written to (an outbound contact): Harborview, Northgate, Lumen, Quarry Street,
    Tidepool, Summit, Orbit, Kestrel, Pinecrest = 9. Replied afterwards: Harborview,
    Northgate, Tidepool, Summit, Orbit, Pinecrest = 6. Entered contacted: the same 9;
    entered responded: Harborview, Northgate, Tidepool, Orbit, Pinecrest = 5 (Summit
    replied on 1 December but its stage was never moved); still in contacted: Quarry
    Street, Summit, Kestrel = 3.
    """
    import json

    from partner_followup.cli import main

    db = str(tmp_path / "demo.db")
    assert main(["seed", "--db", db]) == 0
    capsys.readouterr()
    assert main(["metrics", "--db", db, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["response_rate"] == {"contacted_partners": 9, "responded_partners": 6,
                                    "response_rate": pytest.approx(6 / 9)}
    step = next(r for r in out["conversion"] if r["from_stage"] == "contacted")
    assert (step["entered"], step["moved_on"], step["still_in_stage"]) == (9, 5, 3)
    assert main(["metrics", "--db", db]) == 0
    assert "Response rate: 6 of 9 partners written to replied (66.7%)" in capsys.readouterr().out
