"""CSV import for partners, stage history and the contact log.

Each row is checked on its own. A bad row is skipped with a reason that
names the row number and the problem; good rows still load.

Partners are matched on their web domain after it is normalised: lower case,
no scheme, no leading www., no path. So importing the same file twice, or a
sheet where one row says https://www.Acme.example/ and another acme.example,
updates one record instead of creating two. Two partners whose names match
once case, spaces and punctuation are ignored, but whose domains differ, are
both kept and listed in the report as possible duplicates for a person to decide.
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
CHANNELS = ("call", "email", "event", "linkedin", "meeting")
DIRECTIONS = ("in", "out")
DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://")
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0", ""}
# SQLite keeps a whole number in 8 bytes; anything larger fails inside the INSERT.
SQLITE_MAX_INT = 2**63 - 1


@dataclass
class ImportReport:
    source: str
    rows: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: list[tuple[int, str]] = field(default_factory=list)
    # (row, name, domain, other partner's name, other partner's domain); both stay on file
    possible_duplicates: list[tuple[int, str, str, str, str]] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"source": self.source, "rows": self.rows, "inserted": self.inserted,
                "updated": self.updated, "unchanged": self.unchanged,
                "rejected": [{"row": r, "reason": why} for r, why in self.rejected],
                "possible_duplicates": [
                    {"row": r, "name": name, "domain": domain,
                     "similar_name": other_name, "similar_domain": other_domain}
                    for r, name, domain, other_name, other_domain in self.possible_duplicates]}


class RowError(ValueError):
    pass


def _read(path: Path, required: list[str]) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path.name}: missing columns {', '.join(missing)}")
        return [{k: unquote_cell((v or "").strip()) for k, v in row.items() if k} for row in reader]


def unquote_cell(value: str) -> str:
    """Undo the export's formula protection: drop one leading single quote when
    it stands in front of = + - @, a tab, a carriage return or another quote.
    A quote in front of anything else (an apostrophe in '90s Club) is kept."""
    if len(value) > 1 and value[0] == "'" and value[1] in "=+-@\t\r'":
        return value[1:]
    return value


# Field checks. The CSV importer and the API both call these, so a value
# refused in a spreadsheet row is refused in a JSON body with the same words.

def normalise_domain(value: str) -> str:
    """Reduce what people paste into a domain column to the bare domain:
    'https://www.Acme.example/about?x=1' becomes 'acme.example'. A leading www.
    is dropped only when a full domain is left after it, so 'www.example' stays."""
    d = SCHEME_RE.sub("", value.strip().lower())
    d = re.split(r"[/?#]", d, maxsplit=1)[0]
    if d.startswith("www.") and DOMAIN_RE.match(d[4:]):
        d = d[4:]
    return d


def name_key(name: str) -> str:
    """A partner name with case, spaces and punctuation removed, used only to
    spot likely duplicates: 'Acme Club', 'ACME-Club' and 'acme club.' all give 'acmeclub'."""
    return "".join(ch for ch in name.casefold() if ch.isalnum())


def clean_domain(value: str) -> str:
    d = normalise_domain(value)
    if not DOMAIN_RE.match(d):
        raise RowError(f"domain '{value}' is not a web domain like name.example")
    return d


def clean_text(value: str, column: str) -> str:
    v = value.strip()
    if not v:
        raise RowError(f"{column} is blank")
    return v


def clean_date(value: str, column: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise RowError(f"{column} '{value}' is not a date in YYYY-MM-DD form") from None


def clean_flag(value: str, column: str) -> int:
    v = value.strip().lower()
    if v in YES:
        return 1
    if v in NO:
        return 0
    raise RowError(f"{column} '{value}' should be yes or no")


def clean_audience(value: str | int | None) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        n = value
    else:
        try:
            n = int(str(value).replace(",", ""))
        except ValueError:
            raise RowError(f"audience_size '{value}' is not a whole number") from None
    if n < 0:
        raise RowError(f"audience_size {n} is negative")
    if n > SQLITE_MAX_INT:
        raise RowError(f"audience_size {n} is too large to store")
    return n


def clean_tags(values: list[str]) -> list[str]:
    return sorted({t.strip().lower() for t in values if t.strip()})


def clean_channel(value: str) -> str:
    channel = value.strip().lower()
    if channel not in CHANNELS:
        raise RowError(f"channel '{value}' is not one of {', '.join(sorted(CHANNELS))}")
    return channel


def clean_direction(value: str) -> str:
    direction = value.strip().lower()
    if direction not in DIRECTIONS:
        raise RowError(f"direction '{value}' should be in or out")
    return direction


def _partner_id(conn: sqlite3.Connection, domain: str) -> int:
    row = conn.execute("SELECT id FROM partners WHERE partner_key = ?", (domain,)).fetchone()
    if row is None:
        raise RowError(f"no partner with domain '{domain}'; import partners first")
    return row["id"]


def import_partners(conn: sqlite3.Connection, path: str | Path) -> ImportReport:
    path = Path(path)
    report = ImportReport(path.name)
    names = _name_index(conn)
    reported: set[frozenset[str]] = set()  # each pair of domains is listed once per import
    for n, row in enumerate(_read(path, PARTNER_COLUMNS), start=2):  # row 1 is the header
        report.rows += 1
        try:
            name = clean_text(row["name"], "name")
            category = clean_text(row["category"], "category").lower()
            domain = clean_domain(row["domain"])
            rec = {
                "partner_key": domain,
                "name": name,
                "domain": domain,
                "category": category,
                "region": row["region"] or None,
                "audience_size": clean_audience(row["audience_size"]),
                "has_partner_program": clean_flag(row["has_partner_program"], "has_partner_program"),
                "warm_intro": clean_flag(row["warm_intro"], "warm_intro"),
                "owner": row["owner"] or None,
                "created_on": clean_date(row["created_on"], "created_on"),
            }
            tags = clean_tags(row["tags"].split(";"))
        except RowError as e:
            report.rejected.append((n, str(e)))
            continue
        _upsert_partner(conn, rec, tags, report)
        key = name_key(name)
        for other_domain, other_name in sorted(names.get(key, {}).items() if key else ()):
            pair = frozenset((domain, other_domain))
            if other_domain != domain and pair not in reported:
                reported.add(pair)
                report.possible_duplicates.append((n, name, domain, other_name, other_domain))
        for same_name in names.values():  # the row may have renamed this partner
            same_name.pop(domain, None)
        if key:
            names.setdefault(key, {})[domain] = name
    return report


def _name_index(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Partners already on file, grouped by name_key: {key: {domain: name}}."""
    index: dict[str, dict[str, str]] = {}
    for r in conn.execute("SELECT name, partner_key FROM partners"):
        index.setdefault(name_key(r["name"]), {})[r["partner_key"]] = r["name"]
    return index


def _upsert_partner(conn, rec, tags, report) -> None:
    existing = find_partner(conn, rec["partner_key"])
    if existing is None:
        insert_partner(conn, rec, tags)
        report.inserted += 1
        return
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


def find_partner(conn: sqlite3.Connection, partner_key: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM partners WHERE partner_key = ?", (partner_key,)).fetchone()


def insert_partner(conn: sqlite3.Connection, rec: dict, tags: list[str]) -> int:
    """Insert a checked partner record and its tags; returns the new id. The caller commits."""
    cols = ", ".join(rec)
    marks = ", ".join("?" for _ in rec)
    pid = conn.execute(f"INSERT INTO partners ({cols}) VALUES ({marks})", list(rec.values())).lastrowid
    conn.executemany("INSERT INTO partner_tags (partner_id, tag) VALUES (?, ?)", [(pid, t) for t in tags])
    return pid


def insert_contact(conn: sqlite3.Connection, partner_id: int, contacted_on: str, channel: str,
                   direction: str, summary: str) -> int | None:
    """Log one checked contact. Returns its id, or None if the same contact is already logged."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO contacts (partner_id, contacted_on, channel, direction, summary)"
        " VALUES (?, ?, ?, ?, ?)", (partner_id, contacted_on, channel, direction, summary))
    return cur.lastrowid if cur.rowcount else None


def import_stages(conn: sqlite3.Connection, path: str | Path) -> ImportReport:
    """Load stage moves. A move already in the history is skipped, so re-import is safe."""
    path = Path(path)
    report = ImportReport(path.name)
    for n, row in enumerate(_read(path, STAGE_COLUMNS), start=2):
        report.rows += 1
        try:
            pid = _partner_id(conn, clean_domain(row["domain"]))
            on = clean_date(row["entered_on"], "entered_on")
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
            pid = _partner_id(conn, clean_domain(row["domain"]))
            on = clean_date(row["contacted_on"], "contacted_on")
            channel = clean_channel(row["channel"])
            direction = clean_direction(row["direction"])
        except RowError as e:
            report.rejected.append((n, str(e)))
            continue
        if insert_contact(conn, pid, on, channel, direction, row["summary"]) is not None:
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
