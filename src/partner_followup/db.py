"""SQLite schema for partners, tags, contacts, the stage history and follow-up tasks.

The stage history is append-only: SQLite triggers refuse UPDATE and DELETE
on stage_events, so a partner's past can be corrected only by adding a new
event, never by rewriting an old one. followup_tasks, the log of queue items
marked done or snoozed, is append-only in the same way.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .metrics import create_views

SCHEMA = """
CREATE TABLE IF NOT EXISTS partners (
    id                  INTEGER PRIMARY KEY,
    partner_key         TEXT NOT NULL UNIQUE,   -- lower-cased web domain, used to spot duplicates
    name                TEXT NOT NULL,
    domain              TEXT NOT NULL,
    category            TEXT NOT NULL,
    region              TEXT,
    audience_size       INTEGER,                -- NULL means unknown
    has_partner_program INTEGER NOT NULL DEFAULT 0 CHECK (has_partner_program IN (0, 1)),
    warm_intro          INTEGER NOT NULL DEFAULT 0 CHECK (warm_intro IN (0, 1)),
    owner               TEXT,
    created_on          TEXT NOT NULL           -- ISO date
);

CREATE TABLE IF NOT EXISTS partner_tags (
    partner_id INTEGER NOT NULL REFERENCES partners(id),
    tag        TEXT NOT NULL,
    PRIMARY KEY (partner_id, tag)
);

CREATE TABLE IF NOT EXISTS contacts (
    id           INTEGER PRIMARY KEY,
    partner_id   INTEGER NOT NULL REFERENCES partners(id),
    contacted_on TEXT NOT NULL,                 -- ISO date
    channel      TEXT NOT NULL CHECK (channel IN ('email', 'call', 'meeting', 'linkedin', 'event')),
    direction    TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    summary      TEXT NOT NULL DEFAULT '',
    UNIQUE (partner_id, contacted_on, channel, direction, summary)
);

CREATE TABLE IF NOT EXISTS stage_events (
    id         INTEGER PRIMARY KEY,
    partner_id INTEGER NOT NULL REFERENCES partners(id),
    stage      TEXT NOT NULL,
    entered_on TEXT NOT NULL,                   -- ISO date
    reason     TEXT
);

-- One row per action taken on a follow-up queue item. stage_event_id and
-- contact_id record what the item was based on when the action was taken
-- (the partner's current stage event and latest contact); the action stops
-- applying as soon as either changes, that is at the next contact or stage move.
CREATE TABLE IF NOT EXISTS followup_tasks (
    id             INTEGER PRIMARY KEY,
    partner_id     INTEGER NOT NULL REFERENCES partners(id),
    action         TEXT NOT NULL CHECK (action IN ('done', 'snoozed')),
    acted_on       TEXT NOT NULL,                -- ISO date
    due_on         TEXT NOT NULL,                -- due date of the item acted on
    snooze_until   TEXT,                         -- ISO date; only for snoozed
    note           TEXT NOT NULL DEFAULT '',
    stage_event_id INTEGER NOT NULL REFERENCES stage_events(id),
    contact_id     INTEGER REFERENCES contacts(id),
    CHECK ((action = 'snoozed') = (snooze_until IS NOT NULL)),
    CHECK (snooze_until IS NULL OR snooze_until > acted_on)
);

CREATE INDEX IF NOT EXISTS idx_followup_tasks_partner ON followup_tasks(partner_id, acted_on, id);
CREATE INDEX IF NOT EXISTS idx_stage_events_partner ON stage_events(partner_id, entered_on, id);
CREATE INDEX IF NOT EXISTS idx_contacts_partner ON contacts(partner_id, contacted_on);

CREATE TRIGGER IF NOT EXISTS stage_events_no_update
BEFORE UPDATE ON stage_events
BEGIN
    SELECT RAISE(ABORT, 'stage history is append-only');
END;

CREATE TRIGGER IF NOT EXISTS stage_events_no_delete
BEFORE DELETE ON stage_events
BEGIN
    SELECT RAISE(ABORT, 'stage history is append-only');
END;

CREATE TRIGGER IF NOT EXISTS followup_tasks_no_update
BEFORE UPDATE ON followup_tasks
BEGIN
    SELECT RAISE(ABORT, 'follow-up task history is append-only');
END;

CREATE TRIGGER IF NOT EXISTS followup_tasks_no_delete
BEFORE DELETE ON followup_tasks
BEGIN
    SELECT RAISE(ABORT, 'follow-up task history is append-only');
END;
"""


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a database, turn on foreign keys and make sure the schema and metric views exist."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    create_views(conn)
    return conn
