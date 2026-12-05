"""Done and snoozed follow-up items, checked against a calendar by hand.

November 2026: Mon 16, Tue 17, Wed 18, Thu 19, Fri 20, Sat 21, Sun 22, Mon 23,
Tue 24, Wed 25, Thu 26 (Thanksgiving), Fri 27, Sat 28, Sun 29, Mon 30.
December 2026: Tue 1, Wed 2, Thu 3, Fri 4, Sat 5, Sun 6, Mon 7, ... Fri 11,
Sat 12, Sun 13, Mon 14, ... Thu 24, Fri 25 (Christmas), Sat 26, Sun 27, Mon 28.

The partner "Alpha" is contacted on Monday 16 November and waits 5 business
days: Tue 17, Wed 18, Thu 19, Fri 20, Mon 23. It is due on Monday 23 November.
"""

import sqlite3
from datetime import date

import pytest

from partner_followup.db import connect
from partner_followup.followups import FollowUpConfig, Wait, first_business_day_from, queue
from partner_followup.pipeline import move
from partner_followup.tasks import TaskRefused, record, task_history

HOLIDAYS = frozenset({date(2026, 11, 26), date(2026, 12, 25)})
CFG = FollowUpConfig(
    waits={"researched": Wait(2, "send first outreach"), "contacted": Wait(5, "send a follow-up")},
    holidays=HOLIDAYS,
)


@pytest.fixture
def conn():
    return connect()


def _contact(conn, pid, on, direction="out"):
    conn.execute(
        "INSERT INTO contacts (partner_id, contacted_on, channel, direction, summary) VALUES (?, ?, 'email', ?, '')",
        (pid, on, direction),
    )


@pytest.fixture
def alpha(conn):
    pid = conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, created_on)"
        " VALUES ('alpha.example', 'Alpha', 'alpha.example', 'media', '2026-11-16')"
    ).lastrowid
    for stage in ("identified", "researched", "contacted"):
        move(conn, pid, stage, "2026-11-16")
    _contact(conn, pid, "2026-11-16")
    return pid


def _due(conn, day: str) -> list:
    return queue(conn, date.fromisoformat(day), config=CFG)


def test_alpha_is_due_on_monday_23_november(conn, alpha):
    assert _due(conn, "2026-11-20") == []
    [item] = _due(conn, "2026-11-23")
    assert item.due_on == "2026-11-23" and item.snoozed_until is None


def test_first_business_day_from():
    assert first_business_day_from(date(2026, 12, 9), HOLIDAYS) == date(2026, 12, 9)    # Wed stays
    assert first_business_day_from(date(2026, 12, 12), HOLIDAYS) == date(2026, 12, 14)  # Sat -> Mon
    assert first_business_day_from(date(2026, 11, 26), HOLIDAYS) == date(2026, 11, 27)  # Thanksgiving -> Fri
    assert first_business_day_from(date(2026, 12, 25), HOLIDAYS) == date(2026, 12, 28)  # Christmas (Fri) -> Mon


def test_snooze_to_a_weekday_comes_back_that_day(conn, alpha):
    out = record(conn, alpha, "snoozed", date(2026, 12, 4), until=date(2026, 12, 9),
                 note="board meets on the 8th", config=CFG)
    assert out["back_on"] == "2026-12-09" and out["due_on"] == "2026-11-23"
    assert _due(conn, "2026-12-04") == [] and _due(conn, "2026-12-08") == []
    [item] = _due(conn, "2026-12-09")
    # Due again on the day it comes back, so 0 days overdue, not the 11 it would
    # have been since 23 November (24, 25, 27, 30 Nov and 1-4, 7-9 Dec; not 26 Nov).
    assert item.due_on == "2026-12-09" and item.business_days_overdue == 0
    assert item.snoozed_until == "2026-12-09"
    assert "snoozed on 2026-12-04 until 2026-12-09 (board meets on the 8th)" in item.reason
    [item] = _due(conn, "2026-12-11")
    assert item.business_days_overdue == 2  # Thu 10, Fri 11


def test_snooze_to_a_saturday_comes_back_on_monday(conn, alpha):
    record(conn, alpha, "snoozed", date(2026, 12, 4), until=date(2026, 12, 12), note="after the fair", config=CFG)
    assert _due(conn, "2026-12-11") == []
    assert _due(conn, "2026-12-12") == []  # Saturday: snooze date reached, but not a business day
    assert _due(conn, "2026-12-13") == []
    [item] = _due(conn, "2026-12-14")
    assert item.due_on == "2026-12-14" and item.business_days_overdue == 0


def test_snooze_to_holidays_comes_back_the_next_business_day(conn, alpha):
    # Tue 24 Nov, snoozed to Thanksgiving: back Friday 27.
    out = record(conn, alpha, "snoozed", date(2026, 11, 24), until=date(2026, 11, 26), note="call Friday", config=CFG)
    assert out["back_on"] == "2026-11-27"
    assert _due(conn, "2026-11-26") == []
    [item] = _due(conn, "2026-11-27")
    assert item.due_on == "2026-11-27"
    # Snoozed again on Mon 30 Nov, to Christmas Day (a Friday): back Monday 28 Dec.
    out = record(conn, alpha, "snoozed", date(2026, 11, 30), until=date(2026, 12, 25), note="budget opens in Q1",
                 config=CFG)
    assert out["back_on"] == "2026-12-28" and out["due_on"] == "2026-11-27"
    assert _due(conn, "2026-12-24") == [] and _due(conn, "2026-12-25") == []
    [item] = _due(conn, "2026-12-28")
    assert item.due_on == "2026-12-28" and item.snoozed_until == "2026-12-25"


def test_done_item_stays_out_until_the_next_contact(conn, alpha):
    record(conn, alpha, "done", date(2026, 12, 4), note="sent the case study", config=CFG)
    for day in ("2026-12-04", "2026-12-14", "2027-03-01"):
        assert _due(conn, day) == []
    # The queue for a day before the action is unchanged.
    [item] = _due(conn, "2026-12-03")
    assert item.due_on == "2026-11-23"
    # Next contact, Mon 7 Dec: a new item due 5 business days later, Mon 14 Dec.
    _contact(conn, alpha, "2026-12-07")
    assert _due(conn, "2026-12-11") == []
    [item] = _due(conn, "2026-12-14")
    assert item.due_on == "2026-12-14" and item.last_contact == "2026-12-07"


def test_contact_logged_the_same_day_as_done_restarts_the_clock(conn, alpha):
    record(conn, alpha, "done", date(2026, 12, 4), config=CFG)
    _contact(conn, alpha, "2026-12-04")  # the follow-up email itself, logged after marking done
    assert _due(conn, "2026-12-10") == []
    [item] = _due(conn, "2026-12-11")  # Mon 7, Tue 8, Wed 9, Thu 10, Fri 11
    assert item.due_on == "2026-12-11"


def test_stage_move_after_done_makes_a_new_item(conn):
    pid = conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, created_on)"
        " VALUES ('beta.example', 'Beta', 'beta.example', 'media', '2026-11-30')"
    ).lastrowid
    move(conn, pid, "identified", "2026-11-30")
    move(conn, pid, "researched", "2026-11-30")  # Mon + 2 = Wed 2 Dec
    [item] = _due(conn, "2026-12-02")
    record(conn, pid, "done", date(2026, 12, 2), note="outreach drafted", config=CFG)
    assert _due(conn, "2026-12-03") == []
    # Moved to contacted on Thu 3 Dec without a logged contact: Thu + 5 = Thu 10 Dec.
    move(conn, pid, "contacted", "2026-12-03")
    assert _due(conn, "2026-12-09") == []
    [item] = _due(conn, "2026-12-10")
    assert item.stage == "contacted" and item.due_on == "2026-12-10"


def test_reply_during_a_snooze_ends_it(conn, alpha):
    record(conn, alpha, "snoozed", date(2026, 12, 4), until=date(2026, 12, 18), note="travelling", config=CFG)
    _contact(conn, alpha, "2026-12-08", direction="in")
    [item] = _due(conn, "2026-12-08")
    assert item.due_on == "2026-12-08" and "still 'contacted'" in item.reason
    assert item.snoozed_until is None


@pytest.mark.parametrize("kwargs, message", [
    ({"action": "snoozed", "on": date(2026, 12, 4), "until": date(2026, 12, 4), "note": "x"}, "must be after"),
    ({"action": "snoozed", "on": date(2026, 12, 4), "until": date(2026, 12, 9), "note": "  "}, "needs a note"),
    ({"action": "snoozed", "on": date(2026, 12, 4), "note": "x"}, "needs a date"),
    ({"action": "done", "on": date(2026, 12, 4), "until": date(2026, 12, 9)}, "only a snooze"),
    ({"action": "archived", "on": date(2026, 12, 4)}, "unknown action"),
    ({"action": "done", "on": date(2026, 11, 20)}, "not in the follow-up queue on 2026-11-20"),
])
def test_bad_actions_are_refused(conn, alpha, kwargs, message):
    with pytest.raises(TaskRefused, match=message):
        record(conn, alpha, config=CFG, **kwargs)
    assert task_history(conn, alpha, CFG) == []


def test_done_item_cannot_be_marked_again_or_backdated(conn, alpha):
    record(conn, alpha, "done", date(2026, 12, 4), config=CFG)
    with pytest.raises(TaskRefused, match="not in the follow-up queue"):
        record(conn, alpha, "done", date(2026, 12, 7), config=CFG)
    with pytest.raises(TaskRefused, match="before this partner's last follow-up action on 2026-12-04"):
        record(conn, alpha, "snoozed", date(2026, 12, 1), until=date(2026, 12, 9), note="x", config=CFG)


def test_history_is_append_only_and_complete(conn, alpha):
    record(conn, alpha, "snoozed", date(2026, 11, 24), until=date(2026, 11, 26), note="call Friday", config=CFG)
    record(conn, alpha, "done", date(2026, 11, 27), note="called, left a message", config=CFG)
    hist = task_history(conn, alpha, CFG)
    assert [(h["action"], h["acted_on"], h["due_on"], h["snooze_until"], h["back_on"], h["note"]) for h in hist] == [
        ("snoozed", "2026-11-24", "2026-11-23", "2026-11-26", "2026-11-27", "call Friday"),
        ("done", "2026-11-27", "2026-11-27", None, None, "called, left a message"),
    ]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE followup_tasks SET note = 'rewritten'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM followup_tasks")
    assert len(task_history(conn, alpha, CFG)) == 2


def test_database_refuses_a_snooze_without_a_later_date(conn, alpha):
    stage_id = conn.execute("SELECT MAX(id) FROM stage_events").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO followup_tasks (partner_id, action, acted_on, due_on, snooze_until, stage_event_id)"
            " VALUES (?, 'snoozed', '2026-12-04', '2026-11-23', NULL, ?)", (alpha, stage_id))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO followup_tasks (partner_id, action, acted_on, due_on, snooze_until, stage_event_id)"
            " VALUES (?, 'snoozed', '2026-12-04', '2026-11-23', '2026-12-01', ?)", (alpha, stage_id))
