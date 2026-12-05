"""Outreach pipeline: the stages, which moves are allowed, and the history.

Stages in order:
    identified -> researched -> contacted -> responded -> meeting -> proposal -> won
A partner can leave the main line at any open stage for `lost` (closed) or
`parked` (paused). Both need a written reason. A parked partner can be
reopened at `researched` or `contacted`. `won` and `lost` are final.

Every move is a new row in stage_events. Nothing is ever overwritten.
"""

from __future__ import annotations

import sqlite3
from datetime import date

OPEN_STAGES = ("identified", "researched", "contacted", "responded", "meeting", "proposal")
CLOSED_STAGES = ("won", "lost")
STAGES = OPEN_STAGES + CLOSED_STAGES + ("parked",)
NEEDS_REASON = ("lost", "parked")

ALLOWED: dict[str, frozenset[str]] = {
    "identified": frozenset({"researched", "parked", "lost"}),
    "researched": frozenset({"contacted", "parked", "lost"}),
    "contacted": frozenset({"responded", "parked", "lost"}),
    "responded": frozenset({"meeting", "parked", "lost"}),
    "meeting": frozenset({"proposal", "parked", "lost"}),
    "proposal": frozenset({"won", "parked", "lost"}),
    "parked": frozenset({"researched", "contacted", "lost"}),
    "won": frozenset(),
    "lost": frozenset(),
}


class IllegalTransition(ValueError):
    """Raised when a stage move breaks the pipeline rules."""


def history(conn: sqlite3.Connection, partner_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT stage, entered_on, reason FROM stage_events WHERE partner_id = ? ORDER BY entered_on, id",
        (partner_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def current_stage(conn: sqlite3.Connection, partner_id: int) -> str | None:
    row = conn.execute(
        "SELECT stage FROM stage_events WHERE partner_id = ? ORDER BY entered_on DESC, id DESC LIMIT 1",
        (partner_id,),
    ).fetchone()
    return row["stage"] if row else None


def check_move(previous: str | None, previous_on: str | None, stage: str, on: str,
               reason: str | None) -> None:
    """Raise IllegalTransition if moving from `previous` to `stage` on `on` is not allowed."""
    if stage not in STAGES:
        raise IllegalTransition(f"unknown stage '{stage}'")
    try:
        date.fromisoformat(on)
    except ValueError:
        raise IllegalTransition(f"date '{on}' is not YYYY-MM-DD") from None
    if stage in NEEDS_REASON and not (reason and reason.strip()):
        raise IllegalTransition(f"moving to '{stage}' needs a reason")
    if previous is None:
        if stage not in OPEN_STAGES:
            raise IllegalTransition(f"a new partner cannot start at '{stage}'")
        return
    if stage not in ALLOWED[previous]:
        allowed = ", ".join(sorted(ALLOWED[previous])) or "nothing (final stage)"
        raise IllegalTransition(f"cannot move from '{previous}' to '{stage}'; allowed: {allowed}")
    if previous_on and on < previous_on:
        raise IllegalTransition(f"date {on} is before the previous stage date {previous_on}")


def move(conn: sqlite3.Connection, partner_id: int, stage: str, on: str,
         reason: str | None = None) -> None:
    """Append a stage event after checking the rules. The caller commits."""
    last = conn.execute(
        "SELECT stage, entered_on FROM stage_events WHERE partner_id = ? ORDER BY entered_on DESC, id DESC LIMIT 1",
        (partner_id,),
    ).fetchone()
    check_move(last["stage"] if last else None, last["entered_on"] if last else None, stage, on, reason)
    conn.execute(
        "INSERT INTO stage_events (partner_id, stage, entered_on, reason) VALUES (?, ?, ?, ?)",
        (partner_id, stage, on, reason.strip() if reason else None),
    )
