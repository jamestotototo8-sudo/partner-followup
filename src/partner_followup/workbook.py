"""Weekly Excel workbook: the follow-up queue and the pipeline metrics.

Managers read spreadsheets, so once a week (say every Monday) the same
figures the API serves are written into one .xlsx file with two sheets:

Follow-ups
    The follow-up queue on the as-of date, one row per partner, most
    overdue first: owner, stage, fit score, due date, business days
    overdue, last contact and the written reason. Dates are real date
    cells, so the sheet can be sorted and filtered by date.

Pipeline metrics
    Stage conversion and time in stage with the naive and the
    censoring-aware version in neighbouring columns (from compare.py, the
    same numbers GET /metrics returns), then the response rate.
    Conversion cells hold the fraction with a percentage format, so a
    formula in another sheet can use them.

Each sheet starts with a title row and a note row, then a blank row; the
tables start below that. When every partner's domain ends in .example
(the reserved domain the invented demo data uses), the note says the
figures are illustrative only.

Formula injection: openpyxl stores any text starting with "=" as a
formula. Partner names and reasons come from people, so every text cell is
forced to be stored as text; "=HYPERLINK(...)" then shows as those
characters and never runs.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from . import censoring
from .compare import side_by_side
from .followups import FollowUpConfig, queue

FOLLOWUP_SHEET = "Follow-ups"
METRICS_SHEET = "Pipeline metrics"

FOLLOWUP_HEADERS = ["Partner", "Owner", "Stage", "Fit score", "Due on", "Business days overdue",
                    "Last contact", "Days since last contact", "Why it is due"]
CONVERSION_HEADERS = ["Step", "Entered", "Moved on", "Still in stage", "Naive conversion",
                      "Matured", "Moved on within window", "Censoring-aware conversion"]
TIME_HEADERS = ["Stage", "Finished stays", "Open stays", "Naive median days", "Naive mean days",
                "All stays", "Censored", "Kaplan-Meier median days"]
RESPONSE_HEADERS = ["Partners written to", "Replied afterwards", "Response rate"]

HEADER_ROW = 4          # first table header on both sheets
ILLUSTRATIVE = "Invented demo data: every figure in this workbook is illustrative only."
NO_EMAIL = "Nothing here sends email; each row is for a person to act on."

BOLD = Font(bold=True)
PERCENT = "0.0%"
ONE_DECIMAL = "0.0"
DATE = "yyyy-mm-dd"


def is_invented(conn: sqlite3.Connection) -> bool:
    """True when there are partners and every domain ends in .example (RFC 2606)."""
    domains = [r[0] for r in conn.execute("SELECT domain FROM partners")]
    return bool(domains) and all(d.endswith(".example") for d in domains)


def _put(ws, row: int, col: int, value: Any, number_format: str | None = None, bold: bool = False):
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        cell.data_type = "s"  # never a formula, whatever the text starts with
    if number_format and value is not None:
        cell.number_format = number_format
    if bold:
        cell.font = BOLD
    return cell


def _header(ws, row: int, headers: list[str]) -> None:
    for col, text in enumerate(headers, start=1):
        _put(ws, row, col, text, bold=True)


def _widths(ws, widths: list[int]) -> None:
    for col, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = w


def _day(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value[:10])


def followup_sheet(ws, conn: sqlite3.Connection, as_of: date, note: str,
                   rule: Mapping[str, Any] | None, config: FollowUpConfig | None) -> int:
    """Fill the follow-up sheet; returns the number of queue items written."""
    items = queue(conn, as_of, rule, config)
    owners = dict(conn.execute("SELECT id, owner FROM partners").fetchall())
    ws.title = FOLLOWUP_SHEET
    _put(ws, 1, 1, f"Follow-up queue on {as_of.isoformat()}: {len(items)} partners due or overdue",
         bold=True)
    _put(ws, 2, 1, note)
    _header(ws, HEADER_ROW, FOLLOWUP_HEADERS)
    for row, i in enumerate(items, start=HEADER_ROW + 1):
        values = [i.name, owners.get(i.partner_id), i.stage, i.fit_score, _day(i.due_on),
                  i.business_days_overdue, _day(i.last_contact), i.days_since_last_contact,
                  i.reason]
        for col, v in enumerate(values, start=1):
            _put(ws, row, col, v, DATE if col in (5, 7) else None)
        ws.cell(row=row, column=9).alignment = Alignment(wrap_text=True, vertical="top")
    last = HEADER_ROW + max(len(items), 1)
    ws.auto_filter.ref = f"A{HEADER_ROW}:I{last}"
    ws.freeze_panes = f"A{HEADER_ROW + 1}"
    _widths(ws, [34, 8, 12, 9, 12, 12, 13, 12, 80])
    return len(items)


def metrics_sheet(ws, conn: sqlite3.Connection, as_of: date | None, window_days: int,
                  note: str) -> dict:
    """Fill the metrics sheet; returns the figures written (compare.side_by_side)."""
    m = side_by_side(conn, as_of, window_days)
    ws.title = METRICS_SHEET
    when = m["as_of"] or "no stage history yet"
    _put(ws, 1, 1, f"Pipeline metrics as of {when}: naive and censoring-aware side by side "
                   f"({window_days}-day matured window)", bold=True)
    _put(ws, 2, 1, note)

    row = HEADER_ROW
    _header(ws, row, CONVERSION_HEADERS)
    for s in m["conversion"]:
        row += 1
        n, c = s["naive"], s["censoring_aware"]
        values = [f"{s['from_stage']} -> {s['to_stage']}", n["entered"], n["moved_on"],
                  n["still_in_stage"], n["conversion"], c["matured"], c["converted_in_window"],
                  c["conversion"]]
        for col, v in enumerate(values, start=1):
            _put(ws, row, col, v, PERCENT if col in (5, 8) else None)

    row += 2
    _header(ws, row, TIME_HEADERS)
    for s in m["time_in_stage"]:
        row += 1
        n, c = s["naive"], s["censoring_aware"]
        km = c["km_median_days"]
        if km is None and c["stays"]:
            km = "not reached"
        values = [s["stage"], n["finished_stays"], n["open_stays"], n["median_days"],
                  n["mean_days"], c["stays"], c["censored"], km]
        for col, v in enumerate(values, start=1):
            _put(ws, row, col, v, ONE_DECIMAL if col == 5 else None)

    row += 2
    _header(ws, row, RESPONSE_HEADERS)
    rr = m["response_rate"]
    row += 1
    for col, v in enumerate([rr["contacted_partners"], rr["responded_partners"],
                             rr["response_rate"]], start=1):
        _put(ws, row, col, v, PERCENT if col == 3 else None)

    row += 2
    for text in (
        "Naive: counts everything in the database; a partner still in a stage counts as not "
        "converted, and open stays are left out of time in stage.",
        f"Censoring-aware: conversion over partners who entered at least {window_days} days "
        f"before {when}, moving on within {window_days} days; the Kaplan-Meier median counts "
        "open stays as 'at least this long'. 'not reached' means fewer than half the stays "
        "have ended.",
    ):
        _put(ws, row, 1, text)
        row += 1
    ws.freeze_panes = f"A{HEADER_ROW + 1}"
    _widths(ws, [26, 14, 12, 14, 16, 10, 12, 24])
    return m


def build(conn: sqlite3.Connection, as_of: date,
          window_days: int = censoring.DEFAULT_WINDOW_DAYS,
          rule: Mapping[str, Any] | None = None,
          config: FollowUpConfig | None = None) -> Workbook:
    """The two-sheet workbook for the week whose report date is `as_of`.

    Both sheets are as of the same day: the queue is the one for `as_of`,
    and the censoring-aware metrics count a stay still open on `as_of` as
    lasting at least until then.
    """
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    note = ILLUSTRATIVE if is_invented(conn) else NO_EMAIL
    wb = Workbook()
    followup_sheet(wb.active, conn, as_of, note, rule, config)
    metrics_sheet(wb.create_sheet(), conn, as_of, window_days, note)
    # The report date rather than the clock, so the file says which week it describes.
    wb.properties.created = datetime.combine(as_of, time())
    return wb


def to_bytes(wb: Workbook) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def write(wb: Workbook, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
