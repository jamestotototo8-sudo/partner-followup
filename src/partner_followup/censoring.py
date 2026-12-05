"""Censoring-aware pipeline metrics, written out in plain Python.

The naive views in metrics.py treat the database as if every story were
finished. A partner still sitting in a stage is "censored": we know it has
been there at least this long, but not how or when the stay ends. This
module gives the two standard corrections.

Matured-cohort conversion
    Of the partners who first entered a stage at least `window_days` before
    the as-of date (the "matured" cohort, every one of whom has been watched
    for the full window), the share who entered the next stage within
    `window_days` of entering. Partners who entered too recently are left
    out instead of being counted as failures.

Kaplan-Meier time in stage
    Every stay counts. A finished stay is an exit at its length in days; a
    stay still open on the as-of date is censored at its length so far: it
    tells us "lasted at least this long" and is removed from the at-risk
    count after that time. At each day on which at least one stay ended,

        survival = survival before * (1 - exits that day / stays at risk that day)

    Stays censored on the same day as exits are still counted at risk for
    those exits (they had not ended yet). The median is the first day on
    which survival falls to 0.5 or below. If it lands exactly on 0.5, the
    median is the midpoint between that day and the next day with an exit,
    which makes it equal the ordinary median when nothing is censored. If
    survival never reaches 0.5 the median is None: "not reached yet".

Everything is computed as of a date. Stage events after that date are
ignored, and a stay that ended after it counts as still open, so the same
code can freeze a history at a past date.

Survival is kept as an exact fraction, so a hand-worked table and the code
agree to the last digit.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from typing import Iterable

from .metrics import MAIN_LINE, TIMED_STAGES

DEFAULT_WINDOW_DAYS = 30


@dataclass(frozen=True)
class Stay:
    days: int        # length of the stay, or of the part seen so far
    finished: bool   # True if it ended by the as-of date; False means censored


@dataclass(frozen=True)
class SurvivalRow:
    day: int
    at_risk: int
    exits: int
    censored: int
    survival: Fraction   # share of stays still in the stage after this day

    def as_dict(self) -> dict:
        return {"day": self.day, "at_risk": self.at_risk, "exits": self.exits,
                "censored": self.censored, "survival": float(self.survival)}


def survival_table(stays: Iterable[Stay]) -> list[SurvivalRow]:
    """Kaplan-Meier table: one row per distinct day on which a stay ended or was censored."""
    stays = list(stays)
    for s in stays:
        if s.days < 0:
            raise ValueError(f"a stay cannot last {s.days} days")
    at_risk = len(stays)
    survival = Fraction(1)
    rows = []
    for day in sorted({s.days for s in stays}):
        exits = sum(1 for s in stays if s.days == day and s.finished)
        censored = sum(1 for s in stays if s.days == day and not s.finished)
        if exits:
            survival *= 1 - Fraction(exits, at_risk)
        rows.append(SurvivalRow(day, at_risk, exits, censored, survival))
        at_risk -= exits + censored
    return rows


def median_days(table: list[SurvivalRow]) -> float | None:
    """First day survival is 0.5 or below; midpoint to the next exit if exactly 0.5; None if never."""
    exit_rows = [r for r in table if r.exits]
    for i, r in enumerate(exit_rows):
        if r.survival <= Fraction(1, 2):
            if r.survival == Fraction(1, 2) and i + 1 < len(exit_rows):
                return (r.day + exit_rows[i + 1].day) / 2
            return float(r.day)
    return None


def _day(value: str) -> date:
    return date.fromisoformat(value[:10])


def latest_date(conn: sqlite3.Connection) -> date | None:
    """The last date in the stage history: the default as-of date."""
    value = conn.execute("SELECT MAX(entered_on) FROM stage_events").fetchone()[0]
    return None if value is None else _day(value)


def stays_by_stage(conn: sqlite3.Connection, as_of: date,
                   timed: tuple[str, ...] = TIMED_STAGES) -> dict[str, list[Stay]]:
    """Every stay in each timed stage as seen on `as_of`, finished or censored."""
    out: dict[str, list[Stay]] = {s: [] for s in timed}
    rows = conn.execute("SELECT stage, entered_on, left_on FROM stage_spells").fetchall()
    for r in rows:
        if r["stage"] not in out:
            continue  # won and lost are final: no time in stage
        entered = _day(r["entered_on"])
        if entered > as_of:
            continue  # not yet happened on the as-of date
        left = None if r["left_on"] is None else _day(r["left_on"])
        if left is not None and left <= as_of:
            out[r["stage"]].append(Stay((left - entered).days, True))
        else:
            out[r["stage"]].append(Stay((as_of - entered).days, False))
    return out


def km_time_in_stage(conn: sqlite3.Connection, as_of: date | None = None,
                     timed: tuple[str, ...] = TIMED_STAGES) -> list[dict]:
    """Kaplan-Meier median days in each timed stage, with the counts behind it."""
    as_of = as_of or latest_date(conn)
    by_stage = stays_by_stage(conn, as_of, timed) if as_of else {s: [] for s in timed}
    result = []
    for stage, stays in by_stage.items():
        table = survival_table(stays)
        result.append({
            "stage": stage,
            "stays": len(stays),
            "finished": sum(s.finished for s in stays),
            "censored": sum(not s.finished for s in stays),
            "km_median_days": median_days(table),
            "table": [r.as_dict() for r in table],
        })
    return result


def matured_conversion(conn: sqlite3.Connection, as_of: date | None = None,
                       window_days: int = DEFAULT_WINDOW_DAYS,
                       line: tuple[str, ...] = MAIN_LINE) -> list[dict]:
    """Step conversion within `window_days`, over partners who entered at least that long ago."""
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    as_of = as_of or latest_date(conn)
    first: dict[tuple[int, str], date] = {}
    entries: dict[tuple[int, str], list[date]] = {}
    for r in conn.execute("SELECT partner_id, stage, entered_on FROM stage_events"):
        d = _day(r["entered_on"])
        if as_of is None or d > as_of:
            continue
        key = (r["partner_id"], r["stage"])
        entries.setdefault(key, []).append(d)
        if key not in first or d < first[key]:
            first[key] = d
    window = timedelta(days=window_days)
    result = []
    for a, b in zip(line, line[1:]):
        entered = [(pid, d) for (pid, stage), d in first.items() if stage == a]
        matured = [(pid, d) for pid, d in entered if d + window <= as_of]
        converted = sum(
            1 for pid, d in matured
            if any(d <= e <= d + window for e in entries.get((pid, b), []))
        )
        result.append({
            "from_stage": a,
            "to_stage": b,
            "entered": len(entered),
            "matured": len(matured),
            "converted_in_window": converted,
            "conversion": converted / len(matured) if matured else None,
        })
    return result


def report(conn: sqlite3.Connection, as_of: date | None = None,
           window_days: int = DEFAULT_WINDOW_DAYS, line: tuple[str, ...] = MAIN_LINE,
           timed: tuple[str, ...] = TIMED_STAGES, unit: str = "partners") -> str:
    """Both corrections as plain text tables."""
    as_of = as_of or latest_date(conn)
    lines = [f"Matured-cohort conversion as of {as_of}: {unit} who entered at least "
             f"{window_days} days earlier, converted within {window_days} days"]
    lines.append(f"  {'step':<26} {'entered':>7} {'matured':>7} {'converted':>9} {'conversion':>10}")
    for r in matured_conversion(conn, as_of, window_days, line):
        step = f"{r['from_stage']} -> {r['to_stage']}"
        pct = "-" if r["conversion"] is None else f"{100 * r['conversion']:.1f}%"
        lines.append(f"  {step:<26} {r['entered']:>7} {r['matured']:>7} "
                     f"{r['converted_in_window']:>9} {pct:>10}")
    lines.append("")
    lines.append(f"Kaplan-Meier time in stage as of {as_of}, calendar days "
                 "(open stays counted as censored)")
    lines.append(f"  {'stage':<12} {'stays':>5} {'finished':>8} {'censored':>8} {'KM median':>9}")
    for r in km_time_in_stage(conn, as_of, timed):
        med = r["km_median_days"]
        med_text = "-" if not r["stays"] else ("not reached" if med is None else f"{med:g}")
        lines.append(f"  {r['stage']:<12} {r['stays']:>5} {r['finished']:>8} {r['censored']:>8} "
                     f"{med_text:>9}")
    return "\n".join(lines)
