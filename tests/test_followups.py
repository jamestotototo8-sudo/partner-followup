"""Follow-up dates checked against a calendar by hand.

March 2026: Mon 2, Tue 3, Wed 4, Thu 5, Fri 6, Sat 7, Sun 8, Mon 9, ... Fri 13.
"""

from datetime import date

import pytest

from partner_followup.db import connect
from partner_followup.followups import (
    FollowUpConfig,
    Wait,
    add_business_days,
    business_days_between,
    load_config,
    queue,
)
from partner_followup.pipeline import move


def test_add_business_days_skips_weekends():
    assert date(2026, 3, 6).weekday() == 4  # Friday
    assert add_business_days(date(2026, 3, 6), 1) == date(2026, 3, 9)   # Fri + 1 -> Mon
    assert add_business_days(date(2026, 3, 7), 1) == date(2026, 3, 9)   # Sat + 1 -> Mon
    assert add_business_days(date(2026, 3, 4), 5) == date(2026, 3, 11)  # Wed + 5 -> next Wed
    assert add_business_days(date(2026, 3, 4), 0) == date(2026, 3, 4)


def test_business_days_between():
    assert business_days_between(date(2026, 3, 9), date(2026, 3, 13)) == 4  # Tue..Fri
    assert business_days_between(date(2026, 3, 6), date(2026, 3, 9)) == 1   # weekend not counted
    assert business_days_between(date(2026, 3, 9), date(2026, 3, 9)) == 0
    assert business_days_between(date(2026, 3, 9), date(2026, 3, 2)) == 0


@pytest.fixture
def conn():
    return connect()


def _add(conn, name, category="media", audience=None, warm=0):
    return conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, audience_size, warm_intro, created_on)"
        " VALUES (?, ?, ?, ?, ?, ?, '2026-03-02')",
        (name.lower() + ".example", name, name.lower() + ".example", category, audience, warm),
    ).lastrowid


def _contact(conn, pid, on, direction="out", channel="email"):
    conn.execute(
        "INSERT INTO contacts (partner_id, contacted_on, channel, direction, summary) VALUES (?, ?, ?, ?, '')",
        (pid, on, channel, direction),
    )


def test_contacted_partner_due_five_business_days_after_last_outreach(conn):
    pid = _add(conn, "Alpha")
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "researched", "2026-03-02")
    move(conn, pid, "contacted", "2026-03-04")
    _contact(conn, pid, "2026-03-04")  # Wed
    # due Wed 11 March: nothing on Tue 10, due on Wed 11, overdue 2 on Fri 13
    assert queue(conn, date(2026, 3, 10)) == []
    [item] = queue(conn, date(2026, 3, 11))
    assert item.due_on == "2026-03-11" and item.business_days_overdue == 0
    [item] = queue(conn, date(2026, 3, 13))
    assert item.business_days_overdue == 2
    assert item.days_since_last_contact == 9
    assert "no reply yet" in item.reason and "5 business days" in item.reason


def test_researched_with_no_contact_counts_from_stage_date(conn):
    pid = _add(conn, "Beta")
    move(conn, pid, "identified", "2026-03-05")
    move(conn, pid, "researched", "2026-03-06")  # Fri; +2 business days -> Tue 10
    [item] = queue(conn, date(2026, 3, 10))
    assert item.due_on == "2026-03-10"
    assert item.last_contact is None and item.days_since_last_contact is None
    assert "no contact logged" in item.reason


def test_reply_logged_while_still_contacted_is_due_from_reply_day(conn):
    pid = _add(conn, "Gamma")
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "researched", "2026-03-02")
    move(conn, pid, "contacted", "2026-03-02")
    _contact(conn, pid, "2026-03-02")
    _contact(conn, pid, "2026-03-03", direction="in")
    [item] = queue(conn, date(2026, 3, 4))
    assert item.due_on == "2026-03-03" and item.business_days_overdue == 1
    assert "still 'contacted'" in item.reason


def test_closed_partners_never_due(conn):
    won = _add(conn, "Won")
    lost = _add(conn, "Lost")
    for pid in (won, lost):
        move(conn, pid, "identified", "2026-01-05")
    move(conn, lost, "lost", "2026-01-06", reason="not a fit")
    for stage in ("researched", "contacted", "responded", "meeting", "proposal", "won"):
        move(conn, won, stage, "2026-01-06")
    assert queue(conn, date(2026, 6, 1)) == []


def test_future_events_and_contacts_are_ignored(conn):
    pid = _add(conn, "Delta")
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "researched", "2026-03-02")
    move(conn, pid, "contacted", "2026-03-20")  # after as_of: still 'researched' on 13 March
    _contact(conn, pid, "2026-03-20")
    [item] = queue(conn, date(2026, 3, 13))
    assert item.stage == "researched" and item.last_contact is None


def test_order_is_most_overdue_then_highest_fit(conn):
    low = _add(conn, "Low", category="other")
    high = _add(conn, "High", category="accelerator", audience=6000, warm=1)
    older = _add(conn, "Older", category="other")
    for pid in (low, high):
        move(conn, pid, "identified", "2026-03-02")
        move(conn, pid, "researched", "2026-03-04")
    move(conn, older, "identified", "2026-03-02")
    move(conn, older, "researched", "2026-03-02")
    names = [i.name for i in queue(conn, date(2026, 3, 9))]
    # Older due Wed 4 (3 overdue); High and Low due Fri 6 (1 overdue), High has the higher fit
    assert names == ["Older", "High", "Low"]
    assert queue(conn, date(2026, 3, 9))[1].fit_score == 60  # 25 + 20 + 15


# Holiday calendar, checked by hand.
# November 2026: Thu 19, Fri 20, Sat 21, Sun 22, Mon 23, Tue 24, Wed 25,
# Thu 26 (Thanksgiving), Fri 27, Sat 28, Sun 29, Mon 30; December: Tue 1 ... Fri 4.
THANKSGIVING = {date(2026, 11, 26)}


def test_due_date_crosses_a_weekend_and_a_holiday():
    assert date(2026, 11, 26).weekday() == 3  # Thursday
    # Thu 19 + 5: Fri 20 (1), weekend skipped, Mon 23 (2), Tue 24 (3), Wed 25 (4),
    # Thu 26 holiday skipped, Fri 27 (5).
    assert add_business_days(date(2026, 11, 19), 5, THANKSGIVING) == date(2026, 11, 27)
    # Without the holiday the same wait ends on Thanksgiving itself.
    assert add_business_days(date(2026, 11, 19), 5) == date(2026, 11, 26)
    # Wed 25 + 1 jumps the holiday to Fri 27.
    assert add_business_days(date(2026, 11, 25), 1, THANKSGIVING) == date(2026, 11, 27)
    # After Wed 18 up to Fri 4 Dec: 12 weekdays, 11 once Thanksgiving is removed.
    assert business_days_between(date(2026, 11, 18), date(2026, 12, 4)) == 12
    assert business_days_between(date(2026, 11, 18), date(2026, 12, 4), THANKSGIVING) == 11


def _config(holidays=(), **waits):
    return FollowUpConfig(
        waits={stage: Wait(days, f"act on {stage}") for stage, days in waits.items()},
        holidays=frozenset(holidays),
    )


def test_queue_uses_configured_wait_and_holidays(conn):
    pid = _add(conn, "Epsilon")
    move(conn, pid, "identified", "2026-11-16")
    move(conn, pid, "researched", "2026-11-16")
    move(conn, pid, "contacted", "2026-11-19")
    _contact(conn, pid, "2026-11-19")  # Thu
    cfg = _config(THANKSGIVING, contacted=5)
    # Due Fri 27 Nov, not Thu 26: nothing on the 26th.
    assert queue(conn, date(2026, 11, 26), config=cfg) == []
    [item] = queue(conn, date(2026, 11, 27), config=cfg)
    assert item.due_on == "2026-11-27" and item.business_days_overdue == 0
    # Fri 4 Dec: Mon 30, Tue 1, Wed 2, Thu 3, Fri 4 = 5 overdue.
    [item] = queue(conn, date(2026, 12, 4), config=cfg)
    assert item.business_days_overdue == 5
    assert item.reason.startswith("act on contacted") and "wait is 5 business days" in item.reason
    # A team with a 3-day cadence: Thu 19 + 3 = Tue 24.
    [item] = queue(conn, date(2026, 11, 24), config=_config(THANKSGIVING, contacted=3))
    assert item.due_on == "2026-11-24"
    # A stage with no configured wait never appears.
    assert queue(conn, date(2026, 12, 4), config=_config(THANKSGIVING, proposal=5)) == []


def test_shipped_config_matches_the_documented_waits_and_has_thanksgiving():
    cfg = load_config()
    assert {s: w.days for s, w in cfg.waits.items()} == {
        "researched": 2, "contacted": 5, "responded": 2, "meeting": 3, "proposal": 5, "parked": 20,
    }
    assert date(2026, 11, 26) in cfg.holidays
    assert len(cfg.holidays) == 11
    assert all(d.weekday() < 5 for d in cfg.holidays)  # every listed holiday is a weekday


def test_load_config_from_a_file(tmp_path):
    path = tmp_path / "team.toml"
    path.write_text(
        '[waits]\ncontacted = { days = 3, action = "chase" }\n'
        '[calendar]\nholidays = ["2026-12-24", 2026-12-31]\n'
    )
    cfg = load_config(path)
    assert cfg.waits == {"contacted": Wait(3, "chase")}
    assert cfg.holidays == {date(2026, 12, 24), date(2026, 12, 31)}
    # The holidays section is optional.
    path.write_text('[waits]\nproposal = { days = 4, action = "ask" }\n')
    assert load_config(path).holidays == frozenset()


@pytest.mark.parametrize("text, message", [
    ('[waits]\nwon = { days = 1, action = "x" }\n', "not an open stage"),
    ('[waits]\ncontacted = { days = -1, action = "x" }\n', "0 or more"),
    ('[waits]\ncontacted = { days = "5", action = "x" }\n', "0 or more"),
    ('[waits]\n[calendar]\nholidays = ["26/11/2026"]\n', "not a YYYY-MM-DD date"),
])
def test_load_config_rejects_bad_values(tmp_path, text, message):
    path = tmp_path / "bad.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        load_config(path)
