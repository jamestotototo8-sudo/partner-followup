"""Follow-up queue: who needs a nudge today, and why.

Each open stage has a waiting time in business days (Monday to Friday;
public holidays are not known to the app). The clock starts at the most
recent contact with the partner, or at the date the partner entered its
current stage if that is later or there is no contact yet. When the
waiting time has passed, the partner is due; every business day after
that it is overdue by one more day.

One extra check: in the `contacted` stage, if the latest contact is a
reply from the partner, the stage is out of date, and the item is due
from the day of the reply.

Won and lost partners never appear. Nothing here sends a message: the
queue is a list for a person to act on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Mapping

from .fit_score import load_rule, score

# stage -> (business days to wait, what to do)
RULES: dict[str, tuple[int, str]] = {
    "researched": (2, "send first outreach"),
    "contacted": (5, "no reply yet; send a follow-up"),
    "responded": (2, "they replied; propose a meeting time"),
    "meeting": (3, "send the meeting recap and proposal"),
    "proposal": (5, "ask for a decision on the proposal"),
    "parked": (20, "revisit the parked partner"),
}


def add_business_days(start: date, n: int) -> date:
    """Move n business days forward, skipping Saturdays and Sundays."""
    d = start
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def business_days_between(start: date, end: date) -> int:
    """Business days after `start` up to and including `end` (0 if end <= start)."""
    count = 0
    d = start
    while d < end:
        d += timedelta(days=1)
        if d.weekday() < 5:
            count += 1
    return count


@dataclass(frozen=True)
class FollowUp:
    partner_id: int
    name: str
    stage: str
    stage_since: str
    fit_score: int
    fit_lines: list[dict]
    last_contact: str | None
    days_since_last_contact: int | None
    due_on: str
    business_days_overdue: int
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _partner_records(conn: sqlite3.Connection) -> dict[int, dict]:
    partners = {r["id"]: dict(r, tags=[]) for r in conn.execute("SELECT * FROM partners")}
    for r in conn.execute("SELECT partner_id, tag FROM partner_tags ORDER BY tag"):
        partners[r["partner_id"]]["tags"].append(r["tag"])
    return partners


def queue(conn: sqlite3.Connection, as_of: date, rule: Mapping[str, Any] | None = None) -> list[FollowUp]:
    """Partners due or overdue on `as_of`, most overdue first, then by fit score."""
    rule = rule or load_rule()
    cutoff = as_of.isoformat()
    partners = _partner_records(conn)
    current = conn.execute(
        """
        SELECT partner_id, stage, entered_on FROM (
            SELECT partner_id, stage, entered_on,
                   ROW_NUMBER() OVER (PARTITION BY partner_id ORDER BY entered_on DESC, id DESC) AS rn
            FROM stage_events WHERE entered_on <= ?
        ) WHERE rn = 1
        """,
        (cutoff,),
    ).fetchall()
    items = []
    for row in current:
        stage = row["stage"]
        if stage not in RULES:
            continue
        wait, action = RULES[stage]
        last = conn.execute(
            "SELECT contacted_on, direction, channel FROM contacts"
            " WHERE partner_id = ? AND contacted_on <= ? ORDER BY contacted_on DESC, id DESC LIMIT 1",
            (row["partner_id"], cutoff),
        ).fetchone()
        stage_since = date.fromisoformat(row["entered_on"])
        last_on = date.fromisoformat(last["contacted_on"]) if last else None

        if stage == "contacted" and last is not None and last["direction"] == "in" and last_on >= stage_since:
            due = last_on
            reason = f"reply received on {last_on} by {last['channel']}, but stage is still 'contacted'; log the response"
        else:
            anchor = max(stage_since, last_on) if last_on else stage_since
            due = add_business_days(anchor, wait)
            if last_on and last_on >= stage_since:
                since = f"last contact {last_on} ({last['direction']}, {last['channel']})"
            elif last_on:
                since = f"in '{stage}' since {stage_since}; last contact {last_on} was before that"
            else:
                since = f"in '{stage}' since {stage_since}, no contact logged"
            reason = f"{action}: {since}, wait is {wait} business days"
        if due > as_of:
            continue
        partner = partners[row["partner_id"]]
        fit = score(partner, rule)
        items.append(
            FollowUp(
                partner_id=partner["id"],
                name=partner["name"],
                stage=stage,
                stage_since=row["entered_on"],
                fit_score=fit.total,
                fit_lines=[l.__dict__ for l in fit.lines],
                last_contact=last_on.isoformat() if last_on else None,
                days_since_last_contact=(as_of - last_on).days if last_on else None,
                due_on=due.isoformat(),
                business_days_overdue=business_days_between(due, as_of),
                reason=reason,
            )
        )
    items.sort(key=lambda f: (-f.business_days_overdue, -f.fit_score, f.name))
    return items
