"""CSV export of partners, stage history and the contact log.

The files use exactly the columns and value formats the importer reads
(yes/no flags, YYYY-MM-DD dates, tags joined with ';'), so a sheet can be
exported, edited in Google Sheets and imported again.

Formula injection: a spreadsheet treats a cell that starts with = + - @
(or a tab or carriage return) as a formula, so a contact summary such as
=HYPERLINK("http://bad.example","open") would become a live link when the
file is opened. Every such cell is written with a single quote in front,
which spreadsheets read as "this is text". A value that itself starts with a
quote gets one more quote, so the importer can always remove exactly one
quote and get the original back (see importer.unquote_cell).
"""

from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path

from .importer import CONTACT_COLUMNS, PARTNER_COLUMNS, STAGE_COLUMNS

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
QUOTE = "'"


def neutralise(value: str) -> str:
    """Put a single quote in front of a cell a spreadsheet could run as a formula."""
    if value.startswith(FORMULA_START) or value.startswith(QUOTE):
        return QUOTE + value
    return value


def _cell(value) -> str:
    if value is None:
        return ""
    return neutralise(str(value))


def _flag(value: int) -> str:
    return "yes" if value else "no"


def partner_rows(conn: sqlite3.Connection) -> list[list[str]]:
    tags: dict[int, list[str]] = {}
    for r in conn.execute("SELECT partner_id, tag FROM partner_tags ORDER BY partner_id, tag"):
        tags.setdefault(r["partner_id"], []).append(r["tag"])
    return [
        [p["name"], p["domain"], p["category"], p["region"], p["audience_size"],
         _flag(p["has_partner_program"]), _flag(p["warm_intro"]), p["owner"], p["created_on"],
         ";".join(tags.get(p["id"], []))]
        for p in conn.execute("SELECT * FROM partners ORDER BY id")
    ]


def stage_rows(conn: sqlite3.Connection) -> list[list[str]]:
    # Grouped by partner and in date order within each, so the importer sees
    # every move after the one before it, as the pipeline rules require.
    return [list(r) for r in conn.execute(
        "SELECT p.domain, s.stage, s.entered_on, s.reason FROM stage_events s"
        " JOIN partners p ON p.id = s.partner_id ORDER BY p.id, s.entered_on, s.id")]


def contact_rows(conn: sqlite3.Connection) -> list[list[str]]:
    return [list(r) for r in conn.execute(
        "SELECT p.domain, c.contacted_on, c.channel, c.direction, c.summary FROM contacts c"
        " JOIN partners p ON p.id = c.partner_id ORDER BY p.id, c.contacted_on, c.id")]


TABLES = {
    "partners": (PARTNER_COLUMNS, partner_rows),
    "stages": (STAGE_COLUMNS, stage_rows),
    "contacts": (CONTACT_COLUMNS, contact_rows),
}


def to_csv(conn: sqlite3.Connection, table: str) -> tuple[str, int]:
    """One table as CSV text (header row, then one row per record, every cell
    neutralised) and the number of records in it."""
    columns, rows = TABLES[table]
    records = rows(conn)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    for row in records:
        writer.writerow([_cell(v) for v in row])
    return out.getvalue(), len(records)


def export_folder(conn: sqlite3.Connection, folder: str | Path) -> dict[str, int]:
    """Write partners.csv, stages.csv and contacts.csv into a folder; returns records written per file."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    counts = {}
    for table in TABLES:
        text, n = to_csv(conn, table)
        (folder / f"{table}.csv").write_text(text, encoding="utf-8", newline="")
        counts[f"{table}.csv"] = n
    return counts
