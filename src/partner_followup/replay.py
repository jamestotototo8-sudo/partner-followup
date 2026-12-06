"""Replay benchmark: naive against censoring-aware estimates, scored on later outcomes.

The question: on a pipeline that is still running, which number is closer to
what will eventually happen, the naive snapshot or the censoring-aware
version? A live pipeline cannot answer that, because the ending is not known
yet. A finished log can: pretend it is an earlier date, hide everything after
it, estimate, then look at what the rest of the log shows.

For each cutoff day D:

1. Freeze. Keep only events dated D or earlier (timestamps up to
   D 23:59:59 UTC) and map them onto stages from scratch, exactly as the
   live code would on day D. Nothing later is read for the estimates.
2. Estimate, from that frozen database, with the same code as everywhere else:
   naive conversion and naive median time in stage (the SQL views in
   metrics.py), matured-cohort conversion and Kaplan-Meier median time in
   stage (censoring.py, as of D).
3. Score against the full history, for the same cases:
   - conversion a -> b: of the cases that had entered `a` by D, the share
     that entered `b` at any time in the whole log;
   - time in stage s: the median length of the stays in `s` that began by
     D, with their lengths taken from the whole log. Stays still open when
     the log ends are counted as censored (Kaplan-Meier on the full log),
     and how many there are is reported; when none are open this is the
     ordinary median.
4. Absolute error = |estimate - later value|, in percentage points for
   conversion and in days for time in stage. The estimate with the smaller
   error is "closer"; equal errors are a tie; if one estimate does not
   exist (for example no matured cases yet) there is no comparison.

Per cutoff, the naive and the adjusted mean absolute error are taken over the
steps (or stages) where both estimates exist, and the one with the smaller
mean is closer at that cutoff. The counts are reported as they come out,
whichever side they favour.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from . import censoring
from .bpi import Event, case_number, freeze_at
from .bpi_stages import BPI_LINE, BPI_TIMED, CaseHistory, load_database, map_cases
from .metrics import conversion, time_in_stage

STEPS = tuple(f"{a} -> {b}" for a, b in zip(BPI_LINE, BPI_LINE[1:]))
KINDS = ("conversion", "time_in_stage")
UNITS = {"conversion": "percentage points", "time_in_stage": "days"}


def cutoff_end(day: date) -> str:
    """The last timestamp still visible on `day`, in the log's UTC format."""
    return f"{day.isoformat()}T23:59:59Z"


def month_ends(first: date, last: date) -> list[date]:
    """The last day of every month from `first`'s month to `last`'s month."""
    out = []
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(date(y, m, calendar.monthrange(y, m)[1]))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _day(ts: str) -> date:
    return date.fromisoformat(ts[:10])


@dataclass(frozen=True)
class Visible:
    """What could be known on the cutoff day, from the frozen log only."""
    cutoff: date
    events: int                                   # events visible
    cases: int                                    # cases visible
    naive_conversion: dict[str, float | None]     # step -> share
    matured_conversion: dict[str, float | None]
    naive_median: dict[str, float | None]         # stage -> days
    km_median: dict[str, float | None]
    entered: dict[str, list[tuple[int, str]]]     # stage -> (case number, entry date) seen by the cutoff


def visible_estimates(events: Iterable[Event], cutoff: date, window_days: int) -> Visible:
    """Freeze the log at the end of `cutoff` and compute both estimates from what is left."""
    frozen = freeze_at(events, cutoff_end(cutoff))
    cases = map_cases(frozen)
    conn = load_database(cases)
    naive_conv = {f"{r['from_stage']} -> {r['to_stage']}": r["conversion"] for r in conversion(conn)}
    matured = {f"{r['from_stage']} -> {r['to_stage']}": r["conversion"]
               for r in censoring.matured_conversion(conn, cutoff, window_days, BPI_LINE)}
    naive_med = {r["stage"]: r["median_days"] for r in time_in_stage(conn)}
    km_med = {r["stage"]: (r["km_median_days"] if r["stays"] else None)
              for r in censoring.km_time_in_stage(conn, cutoff, BPI_TIMED)}
    entered: dict[str, list[tuple[int, str]]] = {s: [] for s in BPI_LINE}
    for c in cases:
        for e in c.entries:
            if e.stage in entered:
                entered[e.stage].append((case_number(c.case_id), e.entered_at[:10]))
    conn.close()
    return Visible(cutoff, len(frozen), len(cases), naive_conv, matured, naive_med, km_med, entered)


class Outcomes:
    """The full history, used only to score estimates after they are made."""

    def __init__(self, cases: Iterable[CaseHistory]):
        self.by_case = {case_number(c.case_id): c for c in cases}
        self.last_day = max(_day(e.entered_at) for c in self.by_case.values() for e in c.entries)

    def conversion(self, cohort: Iterable[int], to_stage: str) -> tuple[float | None, int]:
        """Share of the cohort that ever entered `to_stage`, and the cohort size."""
        cohort = list(cohort)
        if not cohort:
            return None, 0
        moved = sum(1 for n in cohort if to_stage in self.by_case[n].stages)
        return moved / len(cohort), len(cohort)

    def time_in_stage(self, cohort: Iterable[int], stage: str) -> tuple[float | None, int, int]:
        """Median days in `stage` for the cohort's stays, from the full log.

        Returns (median, stays, stays still open at the end of the log).
        """
        stays = []
        for n in cohort:
            entries = self.by_case[n].entries
            for i, e in enumerate(entries):
                if e.stage != stage:
                    continue
                start = _day(e.entered_at)
                if i + 1 < len(entries):
                    stays.append(censoring.Stay((_day(entries[i + 1].entered_at) - start).days, True))
                else:
                    stays.append(censoring.Stay((self.last_day - start).days, False))
        if not stays:
            return None, 0, 0
        median = censoring.median_days(censoring.survival_table(stays))
        return median, len(stays), sum(not s.finished for s in stays)


def _error(estimate: float | None, truth: float | None, scale: float) -> float | None:
    if estimate is None or truth is None:
        return None
    return round(abs(estimate - truth) * scale, 9)


def _closer(naive_err: float | None, adj_err: float | None) -> str | None:
    if naive_err is None or adj_err is None:
        return None
    if adj_err < naive_err:
        return "adjusted"
    if naive_err < adj_err:
        return "naive"
    return "tie"


def score(visible: Visible, outcomes: Outcomes) -> list[dict]:
    """One row per step and per timed stage at this cutoff, with both errors."""
    rows = []
    for a, b in zip(BPI_LINE, BPI_LINE[1:]):
        step = f"{a} -> {b}"
        cohort = [n for n, _ in visible.entered[a]]
        truth, size = outcomes.conversion(cohort, b)
        naive, adj = visible.naive_conversion[step], visible.matured_conversion[step]
        ne, ae = _error(naive, truth, 100), _error(adj, truth, 100)
        rows.append({"cutoff": visible.cutoff.isoformat(), "kind": "conversion", "metric": step,
                     "cohort": size, "naive": naive, "adjusted": adj, "later": truth,
                     "naive_error": ne, "adjusted_error": ae, "closer": _closer(ne, ae)})
    for stage in BPI_TIMED:
        cohort = sorted({n for n, _ in visible.entered[stage]})
        truth, stays, still_open = outcomes.time_in_stage(cohort, stage)
        naive, adj = visible.naive_median[stage], visible.km_median[stage]
        ne, ae = _error(naive, truth, 1), _error(adj, truth, 1)
        rows.append({"cutoff": visible.cutoff.isoformat(), "kind": "time_in_stage", "metric": stage,
                     "cohort": stays, "open_at_log_end": still_open,
                     "naive": naive, "adjusted": adj, "later": truth,
                     "naive_error": ne, "adjusted_error": ae, "closer": _closer(ne, ae)})
    return rows


def summarise(rows: list[dict], cutoffs: list[date]) -> dict:
    """Per-cutoff mean errors and the closer-counts, per kind and per metric."""
    per_cutoff = []
    for d in cutoffs:
        entry = {"cutoff": d.isoformat()}
        for kind in KINDS:
            both = [r for r in rows if r["cutoff"] == d.isoformat() and r["kind"] == kind
                    and r["closer"] is not None]
            if both:
                n = round(sum(r["naive_error"] for r in both) / len(both), 9)
                a = round(sum(r["adjusted_error"] for r in both) / len(both), 9)
                entry[kind] = {"compared": len(both), "naive_mean_error": n,
                               "adjusted_mean_error": a, "closer": _closer(n, a)}
            else:
                entry[kind] = {"compared": 0, "naive_mean_error": None,
                               "adjusted_mean_error": None, "closer": None}
        per_cutoff.append(entry)
    totals = {}
    for kind in KINDS:
        verdicts = [e[kind]["closer"] for e in per_cutoff]
        totals[kind] = {
            "cutoffs": len(cutoffs),
            "adjusted_closer": verdicts.count("adjusted"),
            "naive_closer": verdicts.count("naive"),
            "tie": verdicts.count("tie"),
            "not_compared": verdicts.count(None),
        }
    per_metric = []
    for kind, metrics in (("conversion", STEPS), ("time_in_stage", BPI_TIMED)):
        for m in metrics:
            verdicts = [r["closer"] for r in rows if r["kind"] == kind and r["metric"] == m]
            per_metric.append({"kind": kind, "metric": m,
                               "adjusted_closer": verdicts.count("adjusted"),
                               "naive_closer": verdicts.count("naive"),
                               "tie": verdicts.count("tie"),
                               "not_compared": verdicts.count(None)})
    return {"per_cutoff": per_cutoff, "cutoffs_closer": totals, "per_metric": per_metric}


def run(events: list[Event], cutoffs: list[date], window_days: int) -> dict:
    """The whole benchmark as one JSON-ready dict."""
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    outcomes = Outcomes(map_cases(events))
    rows, visible_counts = [], []
    for d in cutoffs:
        v = visible_estimates(events, d, window_days)
        visible_counts.append({"cutoff": d.isoformat(), "events": v.events, "cases": v.cases})
        rows.extend(score(v, outcomes))
    return {
        "window_days": window_days,
        "log_last_day": outcomes.last_day.isoformat(),
        "applications": len(outcomes.by_case),
        "events": len(events),
        "cutoffs": [d.isoformat() for d in cutoffs],
        "visible": visible_counts,
        "rows": rows,
        "summary": summarise(rows, cutoffs),
    }


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def _num(x: float | None, digits: int = 1) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


def _days(x: float | None) -> str:
    return "-" if x is None else f"{x:g}"


def markdown(result: dict, source: str) -> str:
    """The benchmark as markdown tables."""
    s = result["summary"]
    out = [
        f"# Replay benchmark on {source}",
        "",
        "Written by `scripts/replay.py`. BPI 2017 loan applications, not partnership data.",
        f"{result['applications']} applications, {result['events']} events, log ends "
        f"{result['log_last_day']}. Matured-cohort window: {result['window_days']} days. "
        "Each cutoff hides every event after that day; the estimates use only what is left, "
        "and are scored against the full log for the same cases.",
        "",
        "## Cutoffs where each estimate is closer",
        "",
        "Per cutoff, the mean absolute error over the steps (or stages) where both "
        "estimates exist; the smaller mean is closer.",
        "",
        "| Metric | Cutoffs | Adjusted closer | Naive closer | Tie | Not compared |",
        "|---|---|---|---|---|---|",
    ]
    names = {"conversion": "Conversion (matured cohort vs naive)",
             "time_in_stage": "Median time in stage (Kaplan-Meier vs naive)"}
    for kind in KINDS:
        t = s["cutoffs_closer"][kind]
        out.append(f"| {names[kind]} | {t['cutoffs']} | {t['adjusted_closer']} | "
                   f"{t['naive_closer']} | {t['tie']} | {t['not_compared']} |")
    out += ["", "## Mean absolute error per cutoff", "",
            "| Cutoff | Visible cases | Conversion naive (pp) | Conversion matured (pp) | Closer "
            "| Time naive (days) | Time Kaplan-Meier (days) | Closer |",
            "|---|---|---|---|---|---|---|---|"]
    visible = {v["cutoff"]: v for v in result["visible"]}
    for e in s["per_cutoff"]:
        c, t = e["conversion"], e["time_in_stage"]
        out.append(f"| {e['cutoff']} | {visible[e['cutoff']]['cases']} | "
                   f"{_num(c['naive_mean_error'], 2)} | {_num(c['adjusted_mean_error'], 2)} | "
                   f"{c['closer'] or '-'} | {_num(t['naive_mean_error'], 2)} | "
                   f"{_num(t['adjusted_mean_error'], 2)} | {t['closer'] or '-'} |")
    out += ["", "## Closer counts per step and stage, over all cutoffs", "",
            "| Kind | Step or stage | Adjusted closer | Naive closer | Tie | Not compared |",
            "|---|---|---|---|---|---|"]
    for m in s["per_metric"]:
        out.append(f"| {m['kind']} | {m['metric']} | {m['adjusted_closer']} | "
                   f"{m['naive_closer']} | {m['tie']} | {m['not_compared']} |")
    out += ["", "## Conversion at every cutoff", "",
            "Later = share of the cases that had entered the first stage by the cutoff that "
            "entered the second stage at any time in the full log. Errors in percentage points.",
            "",
            "| Cutoff | Step | Cases | Naive | Matured | Later | Naive error | Matured error | Closer |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in result["rows"]:
        if r["kind"] != "conversion":
            continue
        out.append(f"| {r['cutoff']} | {r['metric']} | {r['cohort']} | {_pct(r['naive'])} | "
                   f"{_pct(r['adjusted'])} | {_pct(r['later'])} | {_num(r['naive_error'])} | "
                   f"{_num(r['adjusted_error'])} | {r['closer'] or '-'} |")
    out += ["", "## Median time in stage at every cutoff", "",
            "Later = median length, in the full log, of the stays in the stage that began by the "
            "cutoff (stays still open when the log ends counted as censored). Errors in days.",
            "",
            "| Cutoff | Stage | Stays | Open at log end | Naive | Kaplan-Meier | Later "
            "| Naive error | KM error | Closer |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for r in result["rows"]:
        if r["kind"] != "time_in_stage":
            continue
        out.append(f"| {r['cutoff']} | {r['metric']} | {r['cohort']} | {r['open_at_log_end']} | "
                   f"{_days(r['naive'])} | {_days(r['adjusted'])} | {_days(r['later'])} | "
                   f"{_days(r['naive_error'])} | {_days(r['adjusted_error'])} | {r['closer'] or '-'} |")
    return "\n".join(out) + "\n"
