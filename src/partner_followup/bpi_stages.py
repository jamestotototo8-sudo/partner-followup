"""Map BPI 2017 application statuses onto an ordered pipeline with won and lost.

The log has ten application statuses (A_ activities). The metric code needs
what a partner history looks like: a few stages in a fixed order, each
entered at a time, ending won, lost or still open. The mapping, with its
reasoning, is in docs/DATA.md; in short:

    A_Create Application, A_Submitted, A_Concept  -> created
    A_Accepted                                    -> accepted
    A_Complete                                    -> offer_sent
    A_Validating, A_Incomplete                    -> validating
    A_Pending                                     -> won   (loan to be paid out)
    A_Denied, A_Cancelled                         -> lost  (bank said no / customer did not go on)

Rules applied to each case, oldest event first:

- A case enters a stage at the first event that maps to it.
- Stages only move forward. An event mapping to the stage the case is
  already in, or an earlier one, adds nothing (A_Incomplete and
  A_Validating alternate inside the validating stage).
- won or lost can follow any open stage and closes the case. Events after
  it are ignored and counted, so a run can report how many there were.
- A case with no won or lost event is open: still in its last stage.
- An activity not in the table stops the run with an error, so a new
  status in a later log is mapped on purpose, not by accident.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

from .bpi import Event, case_number
from .metrics import create_views

BPI_LINE = ("created", "accepted", "offer_sent", "validating", "won")
# Stages a case can leave; won and lost are final, so they have no time in stage.
BPI_TIMED = BPI_LINE[:-1]
OUTCOMES = ("won", "lost")

STAGE_OF = {
    "A_Create Application": "created",
    "A_Submitted": "created",
    "A_Concept": "created",
    "A_Accepted": "accepted",
    "A_Complete": "offer_sent",
    "A_Validating": "validating",
    "A_Incomplete": "validating",
    "A_Pending": "won",
    "A_Denied": "lost",
    "A_Cancelled": "lost",
}

_RANK = {s: i for i, s in enumerate(BPI_TIMED)}


@dataclass(frozen=True)
class StageEntry:
    stage: str
    entered_at: str   # UTC timestamp of the first event of the stage
    activity: str     # the A_ activity that opened it, e.g. A_Denied for a lost case


@dataclass(frozen=True)
class CaseHistory:
    case_id: str
    entries: tuple[StageEntry, ...]
    ignored_after_outcome: int = 0

    @property
    def outcome(self) -> str:
        """'won', 'lost' or 'open'."""
        last = self.entries[-1].stage if self.entries else None
        return last if last in OUTCOMES else "open"

    @property
    def stages(self) -> tuple[str, ...]:
        return tuple(e.stage for e in self.entries)


def map_case(events: Iterable[Event]) -> CaseHistory:
    """Turn one case's application events into its stage history."""
    events = sorted(events, key=lambda e: e.seq)
    if not events:
        raise ValueError("a case needs at least one event")
    case_id = events[0].case_id
    entries: list[StageEntry] = []
    ignored = 0
    for e in events:
        if e.case_id != case_id:
            raise ValueError(f"events from {case_id} and {e.case_id} mixed in one case")
        if e.activity not in STAGE_OF:
            raise ValueError(f"{e.case_id}: activity {e.activity!r} has no stage; add it to STAGE_OF")
        stage = STAGE_OF[e.activity]
        current = entries[-1].stage if entries else None
        if current in OUTCOMES:
            ignored += 1
            continue
        if stage in OUTCOMES or current is None or _RANK[stage] > _RANK[current]:
            entries.append(StageEntry(stage, e.timestamp, e.activity))
    return CaseHistory(case_id, tuple(entries), ignored)


def map_cases(events: Iterable[Event]) -> list[CaseHistory]:
    """Group events by case (in order of first appearance) and map each case."""
    by_case: dict[str, list[Event]] = {}
    for e in events:
        by_case.setdefault(e.case_id, []).append(e)
    return [map_case(evs) for evs in by_case.values()]


def outcome_counts(cases: Iterable[CaseHistory]) -> dict[str, int]:
    c = Counter(case.outcome for case in cases)
    return {k: c.get(k, 0) for k in ("won", "lost", "open")}


def reached_counts(cases: Iterable[CaseHistory]) -> dict[str, int]:
    """How many cases ever entered each stage (lost included)."""
    c = Counter(s for case in cases for s in case.stages)
    return {s: c.get(s, 0) for s in BPI_LINE + ("lost",)}


def offer_cancellations(cases: Iterable[CaseHistory]) -> dict:
    """Cases cancelled straight from offer_sent, and how many calendar days after the offer.

    A case counts when its last two stages are offer_sent then lost by
    A_Cancelled. Days are between the UTC dates of the two entries, as in time in
    stage. Returns the count, the most common gap in days (the smallest on a tie;
    None when there are no such cases) and how many cases had that gap.
    """
    gaps: Counter = Counter()
    for case in cases:
        e = case.entries
        if len(e) >= 2 and e[-1].activity == "A_Cancelled" and e[-2].stage == "offer_sent":
            gaps[(date.fromisoformat(e[-1].entered_at[:10]) - date.fromisoformat(e[-2].entered_at[:10])).days] += 1
    if not gaps:
        return {"cancelled_from_offer": 0, "most_common_days": None, "with_that_gap": 0}
    days = min(gaps, key=lambda d: (-gaps[d], d))
    return {"cancelled_from_offer": sum(gaps.values()), "most_common_days": days, "with_that_gap": gaps[days]}


STAGE_EVENTS = """
CREATE TABLE IF NOT EXISTS stage_events (
    id         INTEGER PRIMARY KEY,
    partner_id INTEGER NOT NULL,   -- the application number, e.g. 652823628
    stage      TEXT NOT NULL,
    entered_on TEXT NOT NULL,      -- UTC date, e.g. 2016-01-04, as in the partner pipeline
    reason     TEXT                -- the A_ activity that opened the stage
);
"""


def load_database(cases: Iterable[CaseHistory], path: str | Path = ":memory:") -> sqlite3.Connection:
    """A database holding the mapped cases in the pipeline's stage_events shape.

    Only stage_events and the metric views are created, with the BPI stage
    line, so metrics.py and censoring.py read it exactly as they read the
    partner database. The column is still called partner_id because that is
    what the metric SQL reads; here it holds the application number.

    Entry times are cut to the UTC date, like partner stage moves, so naive
    and Kaplan-Meier time in stage are both in whole calendar days. Stages
    entered on the same day keep their order through the row id.
    """
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(STAGE_EVENTS)
    conn.executemany(
        "INSERT INTO stage_events (partner_id, stage, entered_on, reason) VALUES (?, ?, ?, ?)",
        [(case_number(c.case_id), e.stage, e.entered_at[:10], e.activity) for c in cases for e in c.entries],
    )
    conn.commit()
    create_views(conn, BPI_LINE, BPI_TIMED)
    return conn


def summary(cases: list[CaseHistory]) -> str:
    """Outcomes and stage counts as plain text."""
    out = outcome_counts(cases)
    lines = [f"Applications: {len(cases)}; won {out['won']}, lost {out['lost']}, open {out['open']}"]
    ignored = sum(c.ignored_after_outcome for c in cases)
    if ignored:
        lines.append(f"Events after a case's outcome, ignored: {ignored}")
    lines.append("Applications that ever entered each stage:")
    for stage, n in reached_counts(cases).items():
        lines.append(f"  {stage:<12} {n:>6}")
    oc = offer_cancellations(cases)
    if oc["cancelled_from_offer"]:
        lines.append(f"Cancelled straight from offer_sent: {oc['cancelled_from_offer']}; "
                     f"most common gap {oc['most_common_days']} calendar days after the offer "
                     f"({oc['with_that_gap']} applications)")
    return "\n".join(lines)
