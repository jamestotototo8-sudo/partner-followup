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

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from .bpi import Event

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
