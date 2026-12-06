"""The daily job: extract, load, transform, check, publish.

One run is for one report date and goes through five steps in order:

extract
    Copy partners.csv, stages.csv and contacts.csv from the source folder,
    count their data rows with a plain CSV reader (not the importer) and
    record a SHA-256 fingerprint of each file.

load
    Import the copies into a fresh, empty SQLite database with the normal
    importer, which checks every row and rejects bad ones with a reason.

transform
    Build the follow-up queue for the report date and the pipeline metrics
    (naive and censoring-aware side by side, from compare.py).

check
    Reconcile row counts for every file. Each source row must be accounted
    for exactly once, as loaded, merged into a row loaded earlier in the same
    file (a repeated partner, move or contact) or rejected:

        source rows = loaded + merged + rejected

    and the database table must hold exactly the rows reported as loaded.
    A file the importer cannot read at all (a missing column) accounts for
    none of its rows, so it fails the first check.

publish
    Only if every check passed: write the digest and the artifacts into a
    temporary folder, then rename it to <out>/<date>/, replacing an earlier
    run for the same date. If a check failed nothing is published; an
    earlier good folder for that date is left as it was, and the failed
    checks are written to <out>/<date>.failed.md instead.

The output depends only on the source files, the report date, the window
and the follow-up config: no clock time, no random ids, rows in a fixed
order, and the Excel file's zip timestamps and "modified" property set to
the report date. Two runs for the same date give byte-identical files.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import sqlite3
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import censoring, workbook
from .compare import side_by_side
from .db import connect
from .export import neutralise
from .followups import FollowUp, FollowUpConfig, load_config, queue
from .importer import ImportReport, import_contacts, import_partners, import_stages

# Source file -> database table that holds its loaded rows.
SOURCES = {"partners.csv": "partners", "stages.csv": "stage_events", "contacts.csv": "contacts"}

DIGEST = "digest.md"
FOLLOWUPS_CSV = "followups.csv"
CONVERSION_CSV = "conversion.csv"
TIME_CSV = "time_in_stage.csv"
RECONCILIATION_CSV = "reconciliation.csv"
REJECTED_CSV = "rejected_rows.csv"
WORKBOOK = "pipeline.xlsx"
ARTIFACTS = (DIGEST, FOLLOWUPS_CSV, CONVERSION_CSV, TIME_CSV, RECONCILIATION_CSV, REJECTED_CSV,
             WORKBOOK)


@dataclass
class FileCheck:
    """Row counts for one source file, source to loaded to rejected."""
    source: str
    table: str
    sha256: str
    source_rows: int
    loaded: int = 0
    merged: int = 0
    rejected: int = 0
    in_database: int = 0
    rejections: list[tuple[int, str]] = field(default_factory=list)
    error: str | None = None   # the whole file could not be read by the importer

    @property
    def accounted(self) -> int:
        return self.loaded + self.merged + self.rejected

    def failures(self) -> list[str]:
        out = []
        if self.error:
            out.append(f"{self.source}: could not be loaded: {self.error}")
        if self.accounted != self.source_rows:
            out.append(f"{self.source}: {self.source_rows} source rows but {self.accounted} accounted "
                       f"for ({self.loaded} loaded + {self.merged} merged + {self.rejected} rejected)")
        if self.in_database != self.loaded:
            out.append(f"{self.source}: {self.loaded} rows reported loaded but {self.in_database} "
                       f"in table {self.table}")
        return out


@dataclass
class RunResult:
    as_of: date
    checks: list[FileCheck]
    published: Path | None
    failed_report: Path | None
    followups: int = 0

    @property
    def ok(self) -> bool:
        return self.published is not None

    def failures(self) -> list[str]:
        return [f for c in self.checks for f in c.failures()]


# ---- extract ---------------------------------------------------------------

def count_rows(path: Path) -> int:
    """Data rows in a CSV file: records after the header, blank lines skipped,
    a quoted line break inside a cell counted as part of one record."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if any(cell.strip() for cell in r)]
    return max(len(rows) - 1, 0)


def extract(source: Path, into: Path) -> list[FileCheck]:
    """Copy the three source files into `into`; count and fingerprint each copy."""
    into.mkdir(parents=True, exist_ok=True)
    checks = []
    for name, table in SOURCES.items():
        if not (source / name).is_file():
            checks.append(FileCheck(name, table, "", 0, error=f"{source / name} does not exist"))
            continue
        data = (source / name).read_bytes()
        (into / name).write_bytes(data)
        checks.append(FileCheck(name, table, hashlib.sha256(data).hexdigest(),
                                count_rows(into / name)))
    return checks


# ---- load ------------------------------------------------------------------

def load(folder: Path, checks: list[FileCheck]) -> sqlite3.Connection:
    """Import the extracted files into a fresh in-memory database, in the
    order partners, stages, contacts, and fill in the loaded counts."""
    conn = connect(":memory:")
    importers = {"partners.csv": import_partners, "stages.csv": import_stages,
                 "contacts.csv": import_contacts}
    for c in checks:
        if c.error:   # not extracted
            continue
        try:
            report: ImportReport = importers[c.source](conn, folder / c.source)
        except ValueError as e:   # missing columns: nothing in the file was read
            c.error = str(e)
            continue
        c.loaded = report.inserted
        c.merged = report.updated + report.unchanged
        c.rejected = len(report.rejected)
        c.rejections = list(report.rejected)
    conn.commit()
    for c in checks:
        c.in_database = conn.execute(f"SELECT COUNT(*) FROM {c.table}").fetchone()[0]
    return conn


# ---- transform -------------------------------------------------------------

def transform(conn: sqlite3.Connection, as_of: date, window_days: int,
              config: FollowUpConfig) -> tuple[list[FollowUp], dict]:
    return queue(conn, as_of, config=config), side_by_side(conn, as_of, window_days)


# ---- artifacts -------------------------------------------------------------

def _csv(header: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else neutralise(str(v)) for v in r])
    return out.getvalue().encode("utf-8")


def _rate(x: float | None) -> str:
    return "" if x is None else f"{x:.4f}"


def followups_csv(items: list[FollowUp], owners: dict[int, str | None]) -> bytes:
    return _csv(["partner", "owner", "stage", "fit_score", "due_on", "business_days_overdue",
                 "last_contact", "days_since_last_contact", "reason"],
                [[i.name, owners.get(i.partner_id), i.stage, i.fit_score, i.due_on,
                  i.business_days_overdue, i.last_contact, i.days_since_last_contact, i.reason]
                 for i in items])


def conversion_csv(m: dict) -> bytes:
    return _csv(["from_stage", "to_stage", "entered", "moved_on", "still_in_stage",
                 "naive_conversion", "matured", "moved_on_within_window",
                 "censoring_aware_conversion"],
                [[s["from_stage"], s["to_stage"], s["naive"]["entered"], s["naive"]["moved_on"],
                  s["naive"]["still_in_stage"], _rate(s["naive"]["conversion"]),
                  s["censoring_aware"]["matured"], s["censoring_aware"]["converted_in_window"],
                  _rate(s["censoring_aware"]["conversion"])] for s in m["conversion"]])


def time_csv(m: dict) -> bytes:
    return _csv(["stage", "finished_stays", "open_stays", "naive_median_days", "naive_mean_days",
                 "all_stays", "censored", "km_median_days"],
                [[s["stage"], s["naive"]["finished_stays"], s["naive"]["open_stays"],
                  s["naive"]["median_days"], s["naive"]["mean_days"],
                  s["censoring_aware"]["stays"], s["censoring_aware"]["censored"],
                  s["censoring_aware"]["km_median_days"]] for s in m["time_in_stage"]])


def reconciliation_csv(checks: list[FileCheck]) -> bytes:
    return _csv(["source", "sha256", "source_rows", "loaded", "merged", "rejected",
                 "table", "rows_in_table", "result"],
                [[c.source, c.sha256, c.source_rows, c.loaded, c.merged, c.rejected, c.table,
                  c.in_database, "fail" if c.failures() else "ok"] for c in checks])


def rejected_csv(checks: list[FileCheck]) -> bytes:
    return _csv(["source", "row", "reason"],
                [[c.source, row, why] for c in checks for row, why in c.rejections])


_MODIFIED = re.compile(rb"<dcterms:modified[^>]*>[^<]*</dcterms:modified>")


def stable_xlsx(data: bytes, as_of: date) -> bytes:
    """Rewrite an openpyxl file so it depends only on its contents: openpyxl
    stamps the save time into docProps/core.xml and into every zip entry,
    which would make two runs differ. Both are set to midnight on `as_of`."""
    stamp = f"{as_of.isoformat()}T00:00:00Z".encode()
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                body = _MODIFIED.sub(
                    b'<dcterms:modified xsi:type="dcterms:W3CDTF">' + stamp + b"</dcterms:modified>",
                    body)
            entry = zipfile.ZipInfo(info.filename, date_time=(as_of.year, as_of.month, as_of.day,
                                                              0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            dst.writestr(entry, body)
    return out.getvalue()


def _cell(v) -> str:
    """A value for a markdown table cell: pipes escaped, None shown as a dash."""
    if v is None:
        return "-"
    return str(v).replace("|", "\\|").replace("\n", " ")


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def _table(header: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(v) for v in r) + " |" for r in rows]
    return lines


def digest(as_of: date, checks: list[FileCheck], items: list[FollowUp], m: dict,
           owners: dict[int, str | None], invented: bool) -> str:
    """The markdown summary of one run, for people to read; the scheduled
    workflow (.github/workflows/daily.yml) shows it as the Actions run summary."""
    out = [f"# Partner follow-up digest for {as_of.isoformat()}", ""]
    if invented:
        out += ["Invented demo data: every figure in this digest is illustrative only.", ""]
    out += [workbook.NO_EMAIL, ""]

    out += ["## Checks: rows reconciled source to loaded to rejected", ""]
    out += _table(["File", "Source rows", "Loaded", "Merged", "Rejected", "Rows in table", "Result"],
                  [[c.source, c.source_rows, c.loaded, c.merged, c.rejected,
                    f"{c.in_database} ({c.table})", "fail" if c.failures() else "ok"]
                   for c in checks])
    out.append("")
    rejected = [(c.source, row, why) for c in checks for row, why in c.rejections]
    if rejected:
        out += [f"{len(rejected)} rows rejected and not loaded:", ""]
        out += [f"- {src} row {row}: {why}" for src, row, why in rejected]
    else:
        out.append("No rows rejected.")
    out.append("")

    out += [f"## Follow-ups due on {as_of.isoformat()}: {len(items)}", ""]
    if items:
        out += _table(["Partner", "Owner", "Stage", "Fit", "Due on", "Business days overdue", "Why"],
                      [[i.name, owners.get(i.partner_id), i.stage, i.fit_score, i.due_on,
                        i.business_days_overdue, i.reason] for i in items])
    else:
        out.append("Nobody is due.")
    out.append("")

    w = m["window_days"]
    out += [f"## Pipeline as of {m['as_of'] or '-'}", "",
            f"Conversion: naive counts everyone; censoring-aware counts only partners who entered "
            f"the stage at least {w} days earlier and moves within {w} days.", ""]
    out += _table(["Step", "Entered", "Moved on", "Still in stage", "Naive", "Matured",
                   f"Moved on within {w} days", "Censoring-aware"],
                  [[f"{s['from_stage']} -> {s['to_stage']}", s["naive"]["entered"],
                    s["naive"]["moved_on"], s["naive"]["still_in_stage"],
                    _pct(s["naive"]["conversion"]), s["censoring_aware"]["matured"],
                    s["censoring_aware"]["converted_in_window"],
                    _pct(s["censoring_aware"]["conversion"])] for s in m["conversion"]])
    out += ["", "Days in stage: the naive median leaves out stays still open; Kaplan-Meier "
                "counts them as 'at least this long' ('not reached' when fewer than half have ended).",
            ""]
    out += _table(["Stage", "Finished stays", "Open stays", "Naive median", "All stays", "Censored",
                   "Kaplan-Meier median"],
                  [[s["stage"], s["naive"]["finished_stays"], s["naive"]["open_stays"],
                    s["naive"]["median_days"], s["censoring_aware"]["stays"],
                    s["censoring_aware"]["censored"],
                    s["censoring_aware"]["km_median_days"]
                    if s["censoring_aware"]["km_median_days"] is not None
                    or not s["censoring_aware"]["stays"] else "not reached"]
                   for s in m["time_in_stage"]])
    rr = m["response_rate"]
    out += ["", f"Response rate: {rr['responded_partners']} of {rr['contacted_partners']} partners "
                f"written to replied afterwards ({_pct(rr['response_rate'])}).", ""]

    out += ["## Source files", ""]
    out += _table(["File", "SHA-256"], [[c.source, c.sha256] for c in checks])
    out += ["", "## Artifacts", ""]
    out += [f"- `{name}`" for name in ARTIFACTS]
    return "\n".join(out) + "\n"


def failed_report(as_of: date, checks: list[FileCheck]) -> str:
    out = [f"# Daily job for {as_of.isoformat()}: checks failed, nothing published", ""]
    out += _table(["File", "Source rows", "Loaded", "Merged", "Rejected", "Rows in table", "Result"],
                  [[c.source, c.source_rows, c.loaded, c.merged, c.rejected,
                    f"{c.in_database} ({c.table})", "fail" if c.failures() else "ok"]
                   for c in checks])
    out += ["", "Failed checks:", ""]
    out += [f"- {f}" for c in checks for f in c.failures()]
    return "\n".join(out) + "\n"


def append_summary(result: RunResult, path: str | Path) -> None:
    """Append the run's digest, or its failure report if nothing was published,
    to a markdown file. In GitHub Actions the file is $GITHUB_STEP_SUMMARY,
    which the run page shows as its summary; appending keeps anything an
    earlier step wrote there."""
    source = result.published / DIGEST if result.ok else result.failed_report
    text = source.read_text(encoding="utf-8")
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(text)


# ---- the run ---------------------------------------------------------------

def run(source: str | Path, out: str | Path, as_of: date,
        window_days: int = censoring.DEFAULT_WINDOW_DAYS,
        config: FollowUpConfig | None = None) -> RunResult:
    """Run every step for `as_of`. Publishes <out>/<as_of>/ only if all checks pass."""
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    source, out = Path(source), Path(out)
    config = config or load_config()
    day = as_of.isoformat()
    staging = out / f".{day}.tmp"
    final = out / day
    failed = out / f"{day}.failed.md"
    if staging.exists():
        shutil.rmtree(staging)

    checks = extract(source, staging / "extract")
    conn = load(staging / "extract", checks)
    items, m = transform(conn, as_of, window_days, config)

    if any(c.failures() for c in checks):
        shutil.rmtree(staging)
        out.mkdir(parents=True, exist_ok=True)
        failed.write_text(failed_report(as_of, checks), encoding="utf-8", newline="")
        return RunResult(as_of, checks, None, failed)

    owners = dict(conn.execute("SELECT id, owner FROM partners").fetchall())
    wb = workbook.build(conn, as_of, window_days, config=config)
    files = {
        DIGEST: digest(as_of, checks, items, m, owners, workbook.is_invented(conn)).encode("utf-8"),
        FOLLOWUPS_CSV: followups_csv(items, owners),
        CONVERSION_CSV: conversion_csv(m),
        TIME_CSV: time_csv(m),
        RECONCILIATION_CSV: reconciliation_csv(checks),
        REJECTED_CSV: rejected_csv(checks),
        WORKBOOK: stable_xlsx(workbook.to_bytes(wb), as_of),
    }
    shutil.rmtree(staging / "extract")
    for name, data in files.items():
        (staging / name).write_bytes(data)
    if final.exists():
        shutil.rmtree(final)
    staging.rename(final)
    if failed.exists():
        failed.unlink()
    return RunResult(as_of, checks, final, None, followups=len(items))
