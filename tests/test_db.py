import sqlite3

import pytest

from partner_followup.db import connect


def _partner(conn):
    cur = conn.execute(
        "INSERT INTO partners (partner_key, name, domain, category, created_on)"
        " VALUES ('a.example', 'A', 'a.example', 'accelerator', '2026-01-05')"
    )
    return cur.lastrowid


def test_schema_creates_all_tables():
    conn = connect()
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"partners", "partner_tags", "contacts", "stage_events", "followup_tasks"} <= names


def test_connect_twice_on_same_file_keeps_data(tmp_path):
    path = tmp_path / "crm.db"
    conn = connect(path)
    _partner(conn)
    conn.commit()
    conn.close()
    again = connect(path)
    assert again.execute("SELECT COUNT(*) FROM partners").fetchone()[0] == 1


def test_stage_history_cannot_be_updated_or_deleted():
    conn = connect()
    pid = _partner(conn)
    conn.execute(
        "INSERT INTO stage_events (partner_id, stage, entered_on) VALUES (?, 'identified', '2026-01-05')",
        (pid,),
    )
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE stage_events SET stage = 'won'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM stage_events")
    assert conn.execute("SELECT stage FROM stage_events").fetchone()[0] == "identified"


def test_duplicate_partner_key_is_refused():
    conn = connect()
    _partner(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _partner(conn)


def test_contact_needs_existing_partner():
    conn = connect()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO contacts (partner_id, contacted_on, channel, direction) VALUES (99, '2026-01-05', 'email', 'out')"
        )
