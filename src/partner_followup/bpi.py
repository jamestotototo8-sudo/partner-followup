"""Read the BPI Challenge 2017 event log into a plain stage-history table.

The log holds real, anonymised loan applications from a Dutch financial
institute (2016 to early 2017). Each application moves through statuses
such as A_Submitted, A_Accepted, A_Validating and finally A_Pending
(loan paid out), A_Denied or A_Cancelled. That is a pipeline with stages
and outcomes, like a partner pipeline, which is why it is used here to
test the pipeline metric code on real timestamps. It is not partnership
data and is never presented as such.

Only events whose EventOrigin is "Application" are kept: those are the
status changes of the application itself. Workflow and offer events are
dropped.
"""

from __future__ import annotations

import csv
import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Iterable, Iterator

COLUMNS = ["case_id", "seq", "activity", "timestamp"]


@dataclass(frozen=True)
class Event:
    case_id: str
    seq: int          # order of the event inside its case, from 1
    activity: str
    timestamp: str    # UTC, ISO 8601 with a trailing Z, to the second


def _utc(value: str) -> str:
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _attrs(elem: ET.Element) -> dict[str, str]:
    return {child.get("key"): child.get("value") for child in elem if child.tag != "event"}


def parse_xes(stream: IO[bytes]) -> Iterator[list[Event]]:
    """Yield one list of application-status events per trace (case)."""
    for _, elem in ET.iterparse(stream, events=("end",)):
        if elem.tag != "trace":
            continue
        case_id = _attrs(elem).get("concept:name", "")
        events = []
        for ev in elem.iter("event"):
            a = _attrs(ev)
            if a.get("EventOrigin") != "Application":
                continue
            events.append(Event(case_id, len(events) + 1, a["concept:name"], _utc(a["time:timestamp"])))
        elem.clear()
        yield events


def open_log(path: str | Path) -> IO[bytes]:
    path = Path(path)
    return gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")


def case_number(case_id: str) -> int:
    """'Application_652823628' -> 652823628."""
    return int(case_id.rsplit("_", 1)[1])


def write_csv(events: Iterable[Event], path: str | Path) -> int:
    n = 0
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for e in events:
            w.writerow([e.case_id, e.seq, e.activity, e.timestamp])
            n += 1
    return n


def load_events(path: str | Path) -> list[Event]:
    with open(path, newline="") as f:
        return [Event(r["case_id"], int(r["seq"]), r["activity"], r["timestamp"]) for r in csv.DictReader(f)]


def freeze_at(events: Iterable[Event], cutoff: str) -> list[Event]:
    """The log as it looked at `cutoff` (UTC ISO timestamp): every later event removed.

    Cases that had not started by the cutoff disappear entirely, because all
    their events are later.
    """
    return [e for e in events if e.timestamp <= cutoff]
