"""Follow-up tasks: mark a queue item done, or snooze it to a later date.

Each action is a new row in followup_tasks, which the database refuses to
edit or delete, so the list of what was done and put off, by date and with
the note, is a complete history.

Rules:
- Only an item that is in the queue on the action date can be acted on.
  Marking done a partner that is not due would hide its next follow-up.
- A snooze needs a later date and a note saying why ("their board meets
  on the 14th"). The item comes back on that date, or on the next business
  day if the date is a weekend or holiday.
- Actions cannot be backdated before the partner's last recorded action,
  the same rule the stage history follows.
- A done or snooze mark applies to the item as it was when the action was
  taken. The next logged contact or stage move makes a new item, and the
  queue judges that one on its own dates.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any, Mapping

from .followups import FollowUpConfig, basis, first_business_day_from, load_config, queue

ACTIONS = ("done", "snoozed")


class TaskRefused(ValueError):
    """Raised when a done or snooze action breaks the rules above."""


def _row_out(row: sqlite3.Row, holidays) -> dict:
    until = row["snooze_until"]
    return {
        "id": row["id"],
        "partner_id": row["partner_id"],
        "action": row["action"],
        "acted_on": row["acted_on"],
        "due_on": row["due_on"],
        "snooze_until": until,
        "back_on": first_business_day_from(date.fromisoformat(until), holidays).isoformat() if until else None,
        "note": row["note"],
    }


def record(
    conn: sqlite3.Connection,
    partner_id: int,
    action: str,
    on: date,
    until: date | None = None,
    note: str = "",
    rule: Mapping[str, Any] | None = None,
    config: FollowUpConfig | None = None,
) -> dict:
    """Append a done or snoozed action after checking the rules. The caller commits."""
    config = config or load_config()
    note = (note or "").strip()
    if action not in ACTIONS:
        raise TaskRefused(f"unknown action '{action}'; use one of {', '.join(ACTIONS)}")
    if action == "snoozed":
        if until is None:
            raise TaskRefused("a snooze needs a date to come back on")
        if until <= on:
            raise TaskRefused(f"snooze date {until} must be after the action date {on}")
        if not note:
            raise TaskRefused("a snooze needs a note saying why")
    elif until is not None:
        raise TaskRefused("only a snooze takes a date to come back on")

    cutoff = on.isoformat()
    previous = conn.execute(
        "SELECT acted_on FROM followup_tasks WHERE partner_id = ? ORDER BY acted_on DESC, id DESC LIMIT 1",
        (partner_id,),
    ).fetchone()
    if previous and cutoff < previous["acted_on"]:
        raise TaskRefused(f"date {cutoff} is before this partner's last follow-up action on {previous['acted_on']}")
    item = next((i for i in queue(conn, on, rule, config) if i.partner_id == partner_id), None)
    if item is None:
        what = "mark done" if action == "done" else "snooze"
        raise TaskRefused(f"partner {partner_id} is not in the follow-up queue on {cutoff}; nothing to {what}")

    stage, contact = basis(conn, partner_id, cutoff)
    cur = conn.execute(
        "INSERT INTO followup_tasks (partner_id, action, acted_on, due_on, snooze_until, note,"
        " stage_event_id, contact_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (partner_id, action, cutoff, item.due_on, until.isoformat() if until else None, note,
         stage["id"], contact["id"] if contact else None),
    )
    row = conn.execute("SELECT * FROM followup_tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_out(row, config.holidays)


def task_history(conn: sqlite3.Connection, partner_id: int, config: FollowUpConfig | None = None) -> list[dict]:
    """Every done and snoozed action for a partner, oldest first."""
    config = config or load_config()
    rows = conn.execute(
        "SELECT * FROM followup_tasks WHERE partner_id = ? ORDER BY acted_on, id", (partner_id,)
    ).fetchall()
    return [_row_out(r, config.holidays) for r in rows]
