import sqlite3

import pytest

from partner_followup.db import connect
from partner_followup.pipeline import IllegalTransition, current_stage, history, move


@pytest.fixture
def conn_pid():
    conn = connect()
    pid = conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, created_on)"
        " VALUES ('p.example', 'P', 'p.example', 'media', '2026-03-02')"
    ).lastrowid
    return conn, pid


def test_walk_the_main_line_to_won(conn_pid):
    conn, pid = conn_pid
    steps = ["identified", "researched", "contacted", "responded", "meeting", "proposal", "won"]
    for i, stage in enumerate(steps):
        move(conn, pid, stage, f"2026-03-{2 + i:02d}")
    assert current_stage(conn, pid) == "won"
    assert [h["stage"] for h in history(conn, pid)] == steps


def test_cannot_skip_stages(conn_pid):
    conn, pid = conn_pid
    move(conn, pid, "identified", "2026-03-02")
    with pytest.raises(IllegalTransition, match="cannot move from 'identified' to 'meeting'"):
        move(conn, pid, "meeting", "2026-03-03")
    assert current_stage(conn, pid) == "identified"


def test_lost_and_parked_need_a_reason(conn_pid):
    conn, pid = conn_pid
    move(conn, pid, "identified", "2026-03-02")
    with pytest.raises(IllegalTransition, match="needs a reason"):
        move(conn, pid, "lost", "2026-03-03")
    with pytest.raises(IllegalTransition, match="needs a reason"):
        move(conn, pid, "parked", "2026-03-03", reason="   ")
    move(conn, pid, "parked", "2026-03-03", reason="budget frozen until Q3")
    assert history(conn, pid)[-1]["reason"] == "budget frozen until Q3"


def test_parked_can_reopen_but_final_stages_cannot(conn_pid):
    conn, pid = conn_pid
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "parked", "2026-03-03", reason="no contact found")
    move(conn, pid, "contacted", "2026-04-01")
    move(conn, pid, "lost", "2026-04-20", reason="chose another vendor")
    with pytest.raises(IllegalTransition, match="final stage"):
        move(conn, pid, "contacted", "2026-05-01")


def test_new_partner_cannot_start_closed(conn_pid):
    conn, pid = conn_pid
    with pytest.raises(IllegalTransition, match="cannot start"):
        move(conn, pid, "won", "2026-03-02")


def test_dates_cannot_go_backwards_and_must_be_iso(conn_pid):
    conn, pid = conn_pid
    move(conn, pid, "identified", "2026-03-10")
    with pytest.raises(IllegalTransition, match="before the previous"):
        move(conn, pid, "researched", "2026-03-09")
    with pytest.raises(IllegalTransition, match="YYYY-MM-DD"):
        move(conn, pid, "researched", "10/03/2026")
    move(conn, pid, "researched", "2026-03-10")  # same day is fine


def test_unknown_stage(conn_pid):
    conn, pid = conn_pid
    with pytest.raises(IllegalTransition, match="unknown stage"):
        move(conn, pid, "negotiation", "2026-03-02")


def test_history_is_never_overwritten(conn_pid):
    conn, pid = conn_pid
    move(conn, pid, "identified", "2026-03-02")
    move(conn, pid, "researched", "2026-03-04")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE stage_events SET entered_on = '2026-01-01' WHERE partner_id = ?", (pid,))
    assert [h["entered_on"] for h in history(conn, pid)] == ["2026-03-02", "2026-03-04"]
