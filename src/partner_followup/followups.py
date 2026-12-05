"""Follow-up queue: who needs a nudge today, and why.

Each open stage has a waiting time in business days: Monday to Friday,
minus any holiday dates. Waits and holidays are read from followups.toml,
next to fit_score.toml, so a team can change its cadence without touching
the code. The clock starts at the most
recent contact with the partner, or at the date the partner entered its
current stage if that is later or there is no contact yet. When the
waiting time has passed, the partner is due; every business day after
that it is overdue by one more day.

One extra check: in the `contacted` stage, if the latest contact is a
reply from the partner, the stage is out of date, and the item is due
from the day of the reply.

A queue item can be marked done or snoozed (see tasks.py). A done item
leaves the queue until the next contact or stage move; a snoozed item
leaves it until the snooze date, or the first business day after it if
that date is a weekend or holiday, and comes back due on that day. Like a
done mark, a snooze lapses at the next contact or stage move, because the
item it was set on no longer exists.

Won and lost partners never appear. Nothing here sends a message: the
queue is a list for a person to act on.
"""

from __future__ import annotations

import sqlite3
import tomllib
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from importlib import resources
from pathlib import Path
from typing import Any, Collection, Mapping

from .fit_score import load_rule, score
from .pipeline import OPEN_STAGES

# Stages a partner can wait in; won and lost are closed and never followed up.
WAITABLE_STAGES = OPEN_STAGES + ("parked",)

@dataclass(frozen=True)
class Wait:
    days: int
    action: str


@dataclass(frozen=True)
class FollowUpConfig:
    waits: dict[str, Wait]
    holidays: frozenset[date] = frozenset()


def load_config(path: str | Path | None = None) -> FollowUpConfig:
    """Read waits and holidays; by default the file shipped with the package."""
    if path is None:
        text = resources.files("partner_followup").joinpath("followups.toml").read_text()
    else:
        text = Path(path).read_text()
    raw = tomllib.loads(text)
    waits = {}
    for stage, entry in raw.get("waits", {}).items():
        if stage not in WAITABLE_STAGES:
            raise ValueError(f"waits: '{stage}' is not an open stage; use one of {', '.join(WAITABLE_STAGES)}")
        days = entry.get("days")
        if not isinstance(days, int) or isinstance(days, bool) or days < 0:
            raise ValueError(f"waits.{stage}.days must be a whole number of 0 or more, got {days!r}")
        waits[stage] = Wait(days, str(entry.get("action", "follow up")))
    holidays = set()
    for value in raw.get("calendar", {}).get("holidays", []):
        try:
            holidays.add(value if isinstance(value, date) else date.fromisoformat(value))
        except (TypeError, ValueError):
            raise ValueError(f"calendar.holidays: {value!r} is not a YYYY-MM-DD date") from None
    return FollowUpConfig(waits, frozenset(holidays))


def is_business_day(d: date, holidays: Collection[date] = ()) -> bool:
    return d.weekday() < 5 and d not in holidays


def add_business_days(start: date, n: int, holidays: Collection[date] = ()) -> date:
    """Move n business days forward, skipping weekends and the given holidays."""
    d = start
    while n > 0:
        d += timedelta(days=1)
        if is_business_day(d, holidays):
            n -= 1
    return d


def first_business_day_from(d: date, holidays: Collection[date] = ()) -> date:
    """d itself if it is a business day, otherwise the next one."""
    while not is_business_day(d, holidays):
        d += timedelta(days=1)
    return d


def business_days_between(start: date, end: date, holidays: Collection[date] = ()) -> int:
    """Business days after `start` up to and including `end` (0 if end <= start)."""
    count = 0
    d = start
    while d < end:
        d += timedelta(days=1)
        if is_business_day(d, holidays):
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
    snoozed_until: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _partner_records(conn: sqlite3.Connection) -> dict[int, dict]:
    partners = {r["id"]: dict(r, tags=[]) for r in conn.execute("SELECT * FROM partners")}
    for r in conn.execute("SELECT partner_id, tag FROM partner_tags ORDER BY tag"):
        partners[r["partner_id"]]["tags"].append(r["tag"])
    return partners


def basis(conn: sqlite3.Connection, partner_id: int, cutoff: str) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
    """The partner's current stage event and latest contact on `cutoff`.

    A queue item is computed from these two rows, so they also identify it:
    a done or snooze mark applies only while both are unchanged.
    """
    stage = conn.execute(
        "SELECT id, stage, entered_on FROM stage_events WHERE partner_id = ? AND entered_on <= ?"
        " ORDER BY entered_on DESC, id DESC LIMIT 1",
        (partner_id, cutoff),
    ).fetchone()
    contact = conn.execute(
        "SELECT id, contacted_on, direction, channel FROM contacts"
        " WHERE partner_id = ? AND contacted_on <= ? ORDER BY contacted_on DESC, id DESC LIMIT 1",
        (partner_id, cutoff),
    ).fetchone()
    return stage, contact


def queue(
    conn: sqlite3.Connection,
    as_of: date,
    rule: Mapping[str, Any] | None = None,
    config: FollowUpConfig | None = None,
) -> list[FollowUp]:
    """Partners due or overdue on `as_of`, most overdue first, then by fit score."""
    rule = rule or load_rule()
    config = config or load_config()
    holidays = config.holidays
    cutoff = as_of.isoformat()
    partners = _partner_records(conn)
    current = conn.execute(
        """
        SELECT id, partner_id, stage, entered_on FROM (
            SELECT id, partner_id, stage, entered_on,
                   ROW_NUMBER() OVER (PARTITION BY partner_id ORDER BY entered_on DESC, id DESC) AS rn
            FROM stage_events WHERE entered_on <= ?
        ) WHERE rn = 1
        """,
        (cutoff,),
    ).fetchall()
    items = []
    for row in current:
        stage = row["stage"]
        if stage not in config.waits:
            continue
        wait, action = config.waits[stage].days, config.waits[stage].action
        _, last = basis(conn, row["partner_id"], cutoff)
        stage_since = date.fromisoformat(row["entered_on"])
        last_on = date.fromisoformat(last["contacted_on"]) if last else None

        if stage == "contacted" and last is not None and last["direction"] == "in" and last_on >= stage_since:
            due = last_on
            reason = f"reply received on {last_on} by {last['channel']}, but stage is still 'contacted'; log the response"
        else:
            anchor = max(stage_since, last_on) if last_on else stage_since
            due = add_business_days(anchor, wait, holidays)
            if last_on and last_on >= stage_since:
                since = f"last contact {last_on} ({last['direction']}, {last['channel']})"
            elif last_on:
                since = f"in '{stage}' since {stage_since}; last contact {last_on} was before that"
            else:
                since = f"in '{stage}' since {stage_since}, no contact logged"
            reason = f"{action}: {since}, wait is {wait} business days"
        snoozed_until = None
        task = conn.execute(
            "SELECT action, acted_on, snooze_until, note, stage_event_id, contact_id FROM followup_tasks"
            " WHERE partner_id = ? AND acted_on <= ? ORDER BY acted_on DESC, id DESC LIMIT 1",
            (row["partner_id"], cutoff),
        ).fetchone()
        if (task is not None and task["stage_event_id"] == row["id"]
                and task["contact_id"] == (last["id"] if last else None)):
            if task["action"] == "done":
                continue
            back_on = first_business_day_from(date.fromisoformat(task["snooze_until"]), holidays)
            if as_of < back_on:
                continue
            due = max(due, back_on)
            snoozed_until = task["snooze_until"]
            reason += f"; snoozed on {task['acted_on']} until {snoozed_until}"
            if task["note"]:
                reason += f" ({task['note']})"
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
                business_days_overdue=business_days_between(due, as_of, holidays),
                reason=reason,
                snoozed_until=snoozed_until,
            )
        )
    items.sort(key=lambda f: (-f.business_days_overdue, -f.fit_score, f.name))
    return items
