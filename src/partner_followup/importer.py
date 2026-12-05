"""CSV import for partners, stage history and the contact log.

Each row is checked on its own. A bad row is skipped with a reason that
names the row number and the problem; good rows still load. Partners are
matched on their lower-cased web domain, so importing the same file twice
updates records instead of creating duplicates.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .pipeline import IllegalTransition, check_move

PARTNER_COLUMNS = ["name", "domain", "category", "region", "audience_size",
                   "has_partner_program", "warm_intro", "owner", "created_on", "tags"]
STAGE_COLUMNS = ["domain", "stage", "entered_on", "reason"]
CONTACT_COLUMNS = ["domain", "contacted_on", "channel", "direction", "summary"]
CHANNELS = {"email", "call", "meeting", "linkedin", "event"}
DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0", ""}


@dataclass
class ImportReport:
    source: str
    rows: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: list[tuple[int, str]] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"source": self.source, "rows": self.rows, "inserted": self.inserted,
                "updated": self.updated, "unchanged": self.unchanged,
                "rejected": [{"row": r, "reason": why} for r, why in self.rejected]}


class RowError(ValueError):
    pass


def _read(path: Path, required: list[str]) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path.name}: missing columns {', '.join(missing)}")
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def _domain(value: str) -> str:
    d = value.strip().lower()
    if not DOMAIN_RE.match(d):
        raise RowError(f"domain '{value}' is not a web domain like name.example")
    return d


def _iso(value: str, column: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise RowError(f"{column} '{value}' is not a date in YYYY-MM-DD form") from None


def _flag(value: str, column: str) -> int:
    v = value.lower()
    if v in YES:
        return 1
    if v in NO:
        return 0
    raise RowError(f"{column} '{value}' should be yes or no")


def _audience(value: str) -> int | None:
    if value == "":
        return None
    try:
        n = int(value.replace(",", ""))
    except ValueError:
        raise RowError(f"audience_size '{value}' is not a whole number") from None
    if n < 0:
        raise RowError(f"audience_size {n} is negative")
    return n


def _partner_id(conn: sqlite3.Connection, domain: str) -> int:
    row = conn.execute("SELECT id FROM partners WHERE partner_key = ?", (domain,)).fetchone()
    if row is None:
        raise RowError(f"no partner with domain '{domain}'; import partners first")
    return row["id"]


def import_partners(conn: sqlite3.Connection, path: str | Path) -> ImportReport:
    path = Path(path)
    report = ImportReport(path.name)
    for n, row in enumerate(_read(path, PARTNER_COLUMNS), start=2):  # row 1 is the header
        report.rows += 1
        try:
            if not row["name"]:
                raise RowError("name is blank")
            if not row["category"]:
                raise RowError("category is blank")
            rec = {
                "partner_key": _domain(row["domain"]),
                "name": row["name"],
                "domain": row["domain"].lower(),
                "category": row["category"].lower(),
                "region": row["region"] or None,
                "audience_size": _audience(row["audience_size"]),
                "has_partner_program": _flag(row["has_partner_program"], "has_partner_program"),
                "warm_intro": _flag(row["warm_intro"], "warm_intro"),
                "owner": row["owner"] or None,
                "created_on": _iso(row["created_on"], "created_on"),
            }
            tags = sorted({t.strip().lower() for t in row["tags"].split(";") if t.strip()})
        except RowError as e:
            report.rejected.append((n, str(e)))
            continue
        _upsert_partner(conn, rec, tags, report)
    return report


def _upsert_partner(conn, rec, tags, report) -> None:
    existing = conn.execute("SELECT * FROM partners WHERE partner_key = ?", (rec["partner_key"],)).fetchone()
    if existing is None:
        cols = ", ".join(rec)
        marks = ", ".join("?" for _ in rec)
        pid = conn.execute(f"INSERT INTO partners ({cols}) VALUES ({marks})", list(rec.values())).lastrowid
        report.inserted += 1
    else:
        pid = existing["id"]
        old_tags = [r["tag"] for r in conn.execute(
            "SELECT tag FROM partner_tags WHERE partner_id = ? ORDER BY tag", (pid,))]
        if all(existing[k] == v for k, v in rec.items()) and old_tags == tags:
            report.unchanged += 1
            return
        sets = ", ".join(f"{k} = ?" for k in rec)
        conn.execute(f"UPDATE partners SET {sets} WHERE id = ?", [*rec.values(), pid])
        conn.execute("DELETE FROM partner_tags WHERE partner_id = ?", (pid,))
        report.updated += 1
    conn.executemany("INSERT INTO partner_tags (partner_id, tag) VALUES (?, ?)", [(pid, t) for t in tags])


def import_stages(conn: sqlite3.Connection, path: str | Path) -> ImportReport:
    """Load stage moves. A move already in the history is skipped, so re-import is safe."""
    path = Path(path)
    report = ImportReport(path.name)
    for n, row in enumerate(_read(path, STAGE_COLUMNS), start=2):
        report.rows += 1
        try:
            pid = _partner_id(conn, _domain(row["domain"]))
            on = _iso(row["entered_on"], "entered_on")
            stage = row["stage"].lower()
            if conn.execute(
                "SELECT 1 FROM stage_events WHERE partner_id = ? AND stage = ? AND entered_on = ?",
                (pid, stage, on),
            ).fetchone():
                report.unchanged += 1
                continue
            last = conn.execute(
                "SELECT stage, entered_on FROM stage_events WHERE partner_id = ?"
                " ORDER BY entered_on DESC, id DESC LIMIT 1", (pid,)).fetchone()
            check_move(last["stage"] if last else None, last["entered_on"] if last else None,
                       stage, on, row.get("reason"))
        except (RowError, IllegalTransition) as e:
            report.rejected.append((n, str(e)))
            continue
        conn.execute("INSERT INTO stage_events (partner_id, stage, entered_on, reason) VALUES (?, ?, ?, ?)",
                     (pid, stage, on, row.get("reason") or None))
        report.inserted += 1
    return report


def import_contacts(conn: sqlite3.Connection, path: str | Path) -> ImportReport:
    path = Path(path)
    report = ImportReport(path.name)
    for n, row in enumerate(_read(path, CONTACT_COLUMNS), start=2):
        report.rows += 1
        try:
            pid = _partner_id(conn, _domain(row["domain"]))
            on = _iso(row["contacted_on"], "contacted_on")
            channel = row["channel"].lower()
            if channel not in CHANNELS:
                raise RowError(f"channel '{row['channel']}' is not one of {', '.join(sorted(CHANNELS))}")
            direction = row["direction"].lower()
            if direction not in ("in", "out"):
                raise RowError(f"direction '{row['direction']}' should be in or out")
        except RowError as e:
            report.rejected.append((n, str(e)))
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO contacts (partner_id, contacted_on, channel, direction, summary)"
            " VALUES (?, ?, ?, ?, ?)", (pid, on, channel, direction, row["summary"]))
        if cur.rowcount:
            report.inserted += 1
        else:
            report.unchanged += 1
    return report


def import_folder(conn: sqlite3.Connection, folder: str | Path) -> list[ImportReport]:
    """Import partners.csv, stages.csv and contacts.csv from one folder, in that order."""
    folder = Path(folder)
    reports = [
        import_partners(conn, folder / "partners.csv"),
        import_stages(conn, folder / "stages.csv"),
        import_contacts(conn, folder / "contacts.csv"),
    ]
    conn.commit()
    return reports
