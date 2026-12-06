"""Naive and censoring-aware pipeline metrics, side by side.

The `metrics` command prints the two versions as separate tables. A manager
comparing them wants one row per step (or per stage) with both numbers next
to each other, so this module joins them:

conversion
    One row per main-line step: the naive counts and rate from the
    stage_conversion view, then the matured-cohort counts and rate from
    censoring.matured_conversion, as of the same date and window.

time_in_stage
    One row per timed stage: the naive median and mean over finished stays
    from the stage_time view, then the Kaplan-Meier median that also counts
    stays still open on the as-of date.

The naive figures use the whole database; the censoring-aware ones ignore
anything dated after `as_of`. With the default as-of date (the last date in
the stage history) both see the same events. GET /metrics and the weekly
workbook both read from here, so they always show the same numbers.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from . import censoring
from .metrics import conversion, response, time_in_stage


def side_by_side(conn: sqlite3.Connection, as_of: date | None = None,
                 window_days: int = censoring.DEFAULT_WINDOW_DAYS) -> dict:
    """Both versions of conversion and time in stage, plus the response rate."""
    as_of = as_of or censoring.latest_date(conn)
    matured = censoring.matured_conversion(conn, as_of, window_days)
    steps = []
    for naive, cens in zip(conversion(conn), matured):
        steps.append({
            "from_stage": naive["from_stage"],
            "to_stage": naive["to_stage"],
            "naive": {
                "entered": naive["entered"],
                "moved_on": naive["moved_on"],
                "still_in_stage": naive["still_in_stage"],
                "conversion": naive["conversion"],
            },
            "censoring_aware": {
                "matured": cens["matured"],
                "converted_in_window": cens["converted_in_window"],
                "conversion": cens["conversion"],
            },
        })
    km = {r["stage"]: r for r in censoring.km_time_in_stage(conn, as_of)}
    stages = []
    for naive in time_in_stage(conn):
        k = km[naive["stage"]]
        stages.append({
            "stage": naive["stage"],
            "naive": {
                "finished_stays": naive["finished_spells"],
                "open_stays": naive["still_open"],
                "median_days": naive["median_days"],
                "mean_days": naive["mean_days"],
            },
            "censoring_aware": {
                "stays": k["stays"],
                "censored": k["censored"],
                "km_median_days": k["km_median_days"],
            },
        })
    return {
        "as_of": None if as_of is None else as_of.isoformat(),
        "window_days": window_days,
        "conversion": steps,
        "time_in_stage": stages,
        "response_rate": response(conn),
    }
