"""The daily job: extract, load, transform, check, publish.

Row counts worked by hand from data/demo/*.csv (invented partners): the files
have 13, 47 and 26 lines, one of them the header and no cell with a line
break, so 12 partners, 46 stage moves and 25 contacts. Every row is valid, so
on the demo data each file reconciles as source = loaded, 0 merged, 0 rejected.

The follow-up count (8 on Friday 4 December 2026) and the contacted ->
responded row (naive 5 of 9, matured 4 of 6) are the ones worked by hand in
tests/test_workbook.py and tests/test_api_metrics.py; here they only show
that the job publishes the same figures as the rest of the app.
"""

import csv
import io
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from partner_followup import daily_job
from partner_followup.cli import DEMO_FOLDER, main

AS_OF = date(2026, 12, 4)
DAY = "2026-12-04"


def _files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def _source(tmp_path: Path) -> Path:
    src = tmp_path / "source"
    shutil.copytree(DEMO_FOLDER, src, ignore=shutil.ignore_patterns("*.md"))
    return src


def _append(path: Path, line: str) -> None:
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(line + "\n")


def _read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


# ---- the run on the demo data ----------------------------------------------

def test_demo_run_reconciles_and_publishes_every_artifact(tmp_path):
    result = daily_job.run(DEMO_FOLDER, tmp_path / "runs", AS_OF)
    assert result.ok and result.failures() == []
    assert result.published == tmp_path / "runs" / DAY
    counts = {c.source: (c.source_rows, c.loaded, c.merged, c.rejected, c.in_database)
              for c in result.checks}
    assert counts == {"partners.csv": (12, 12, 0, 0, 12),
                      "stages.csv": (46, 46, 0, 0, 46),
                      "contacts.csv": (25, 25, 0, 0, 25)}
    assert sorted(_files(result.published)) == sorted(daily_job.ARTIFACTS)
    # Only the published folder is left: no staging folder, no failure report.
    assert sorted(p.name for p in (tmp_path / "runs").iterdir()) == [DAY]

    rec = _read_csv(result.published / daily_job.RECONCILIATION_CSV)
    assert [(r["source"], r["source_rows"], r["rows_in_table"], r["result"]) for r in rec] == [
        ("partners.csv", "12", "12", "ok"), ("stages.csv", "46", "46", "ok"),
        ("contacts.csv", "25", "25", "ok")]
    assert result.followups == 8
    fu = _read_csv(result.published / daily_job.FOLLOWUPS_CSV)
    assert len(fu) == 8
    assert (fu[0]["partner"], fu[0]["due_on"], fu[0]["business_days_overdue"]) == (
        "Kestrel Launch Lab", "2026-11-18", "11")
    conv = {r["from_stage"]: r for r in _read_csv(result.published / daily_job.CONVERSION_CSV)}
    c = conv["contacted"]
    assert (c["entered"], c["moved_on"], c["naive_conversion"]) == ("9", "5", "0.5556")
    assert (c["matured"], c["moved_on_within_window"], c["censoring_aware_conversion"]) == (
        "6", "4", "0.6667")
    assert _read_csv(result.published / daily_job.REJECTED_CSV) == []

    digest = (result.published / daily_job.DIGEST).read_text(encoding="utf-8")
    assert digest.startswith(f"# Partner follow-up digest for {DAY}\n")
    assert "illustrative only" in digest
    assert "| contacts.csv | 25 | 25 | 0 | 0 | 25 (contacts) | ok |" in digest
    assert "## Follow-ups due on 2026-12-04: 8" in digest
    assert "| contacted -> responded | 9 | 5 | 3 | 55.6% | 6 | 4 | 66.7% |" in digest
    assert "No rows rejected." in digest


def test_two_runs_for_the_same_date_are_byte_identical(tmp_path):
    first = daily_job.run(DEMO_FOLDER, tmp_path / "a", AS_OF).published
    second = daily_job.run(DEMO_FOLDER, tmp_path / "b", AS_OF).published
    before = _files(first)
    assert before == _files(second)
    # Running again into the same folder replaces the run with the same bytes.
    again = daily_job.run(DEMO_FOLDER, tmp_path / "a", AS_OF).published
    assert _files(again) == before


def test_a_different_date_gives_a_different_digest(tmp_path):
    a = daily_job.run(DEMO_FOLDER, tmp_path, AS_OF).published
    b = daily_job.run(DEMO_FOLDER, tmp_path, date(2026, 12, 7)).published
    assert a.name == DAY and b.name == "2026-12-07"
    assert (a / daily_job.DIGEST).read_bytes() != (b / daily_job.DIGEST).read_bytes()


def test_workbook_opens_and_carries_the_report_date_not_the_clock(tmp_path):
    out = daily_job.run(DEMO_FOLDER, tmp_path, AS_OF).published
    wb = load_workbook(out / daily_job.WORKBOOK)
    assert wb.sheetnames == ["Follow-ups", "Pipeline metrics"]
    assert wb["Follow-ups"]["A5"].value == "Kestrel Launch Lab"
    assert wb.properties.modified == datetime(2026, 12, 4)
    assert wb.properties.created == datetime(2026, 12, 4)


# ---- rows merged and rejected still reconcile -------------------------------

def test_merged_and_rejected_rows_are_accounted_for_and_listed(tmp_path):
    src = _source(tmp_path)
    # Row 14: the same partner as row 13 again (same domain, same values) -> merged.
    _append(src / "partners.csv", "Pinecrest Angel Circle,pinecrest-angels.example,other,"
                                  "New York,400,yes,yes,kb,2026-11-16,fintech;founders")
    # Row 15: not a web domain -> rejected.
    _append(src / "partners.csv", "Broken Row,not a domain,other,,,no,no,kb,2026-11-16,")
    # contacts.csv row 27: an unknown channel -> rejected.
    _append(src / "contacts.csv", "pinecrest-angels.example,2026-12-01,fax,out,sent a fax")

    result = daily_job.run(src, tmp_path / "runs", AS_OF)
    assert result.ok
    counts = {c.source: (c.source_rows, c.loaded, c.merged, c.rejected, c.in_database)
              for c in result.checks}
    # 14 = 12 + 1 + 1 and 26 = 25 + 0 + 1: every source row is accounted for once.
    assert counts["partners.csv"] == (14, 12, 1, 1, 12)
    assert counts["contacts.csv"] == (26, 25, 0, 1, 25)
    rejected = _read_csv(result.published / daily_job.REJECTED_CSV)
    assert [(r["source"], r["row"]) for r in rejected] == [("partners.csv", "15"),
                                                          ("contacts.csv", "27")]
    assert "not a web domain" in rejected[0]["reason"]
    digest = (result.published / daily_job.DIGEST).read_text(encoding="utf-8")
    assert "| partners.csv | 14 | 12 | 1 | 1 | 12 (partners) | ok |" in digest
    assert "2 rows rejected and not loaded:" in digest
    assert "- contacts.csv row 27: channel 'fax' is not one of" in digest


def test_an_audience_too_large_to_store_is_rejected_and_the_run_still_reconciles(tmp_path):
    src = _source(tmp_path)
    # Row 14: audience 2**63, one past SQLite's largest whole number. This used to
    # raise OverflowError and stop the job with a traceback instead of a digest.
    _append(src / "partners.csv", "Overflow Club,overflow.example,other,,9223372036854775808,"
                                  "no,no,kb,2026-11-16,")
    result = daily_job.run(src, tmp_path / "runs", AS_OF)
    assert result.ok
    counts = {c.source: (c.source_rows, c.loaded, c.merged, c.rejected, c.in_database)
              for c in result.checks}
    assert counts["partners.csv"] == (13, 12, 0, 1, 12)
    rejected = _read_csv(result.published / daily_job.REJECTED_CSV)
    assert [(r["source"], r["row"], r["reason"]) for r in rejected] == [
        ("partners.csv", "14", "audience_size 9223372036854775808 is too large to store")]


def test_count_rows_skips_blank_lines_and_keeps_a_quoted_line_break_in_one_row(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text('a,b\n1,"two\nlines"\n\n3,4\n', encoding="utf-8")
    assert daily_job.count_rows(f) == 2
    f.write_text("a,b\n", encoding="utf-8")
    assert daily_job.count_rows(f) == 0


# ---- a failed reconciliation stops the publish step ------------------------

def _lossy_contacts(tmp_path):
    """An importer that silently drops the last row, as a truncated read would."""
    real = daily_job.import_contacts

    def lossy(conn, path):
        lines = Path(path).read_text(encoding="utf-8").splitlines(keepends=True)
        cut = tmp_path / "cut" / "contacts.csv"
        cut.parent.mkdir(exist_ok=True)
        cut.write_text("".join(lines[:-1]), encoding="utf-8")
        return real(conn, cut)
    return lossy


def test_a_lost_row_fails_the_check_and_nothing_is_published(tmp_path, monkeypatch):
    monkeypatch.setattr(daily_job, "import_contacts", _lossy_contacts(tmp_path))
    runs = tmp_path / "runs"
    result = daily_job.run(DEMO_FOLDER, runs, AS_OF)
    assert not result.ok and result.published is None
    assert result.failures() == [
        "contacts.csv: 25 source rows but 24 accounted for (24 loaded + 0 merged + 0 rejected)"]
    assert not (runs / DAY).exists()
    assert sorted(p.name for p in runs.iterdir()) == [f"{DAY}.failed.md"]
    report = (runs / f"{DAY}.failed.md").read_text(encoding="utf-8")
    assert "checks failed, nothing published" in report
    assert "| contacts.csv | 25 | 24 | 0 | 0 | 24 (contacts) | fail |" in report


def test_a_failed_run_leaves_the_earlier_good_publish_untouched(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    good = _files(daily_job.run(DEMO_FOLDER, runs, AS_OF).published)
    monkeypatch.setattr(daily_job, "import_contacts", _lossy_contacts(tmp_path))
    assert not daily_job.run(DEMO_FOLDER, runs, AS_OF).ok
    assert _files(runs / DAY) == good
    # Fixed and run again: published, and the failure report is removed.
    monkeypatch.undo()
    assert daily_job.run(DEMO_FOLDER, runs, AS_OF).ok
    assert sorted(p.name for p in runs.iterdir()) == [DAY]
    assert _files(runs / DAY) == good


def test_rows_in_the_table_must_match_rows_reported_loaded(tmp_path, monkeypatch):
    real = daily_job.import_stages

    def overcounting(conn, path):   # reports one more move loaded than it stored
        report = real(conn, path)
        report.inserted += 1
        return report
    monkeypatch.setattr(daily_job, "import_stages", overcounting)
    result = daily_job.run(DEMO_FOLDER, tmp_path / "runs", AS_OF)
    assert not result.ok
    assert result.failures() == [
        "stages.csv: 46 source rows but 47 accounted for (47 loaded + 0 merged + 0 rejected)",
        "stages.csv: 47 rows reported loaded but 46 in table stage_events"]


def test_a_file_with_a_missing_column_fails_through_the_command(tmp_path, capsys):
    src = _source(tmp_path)
    rows = (src / "contacts.csv").read_text(encoding="utf-8").splitlines()
    header = rows[0].split(",")
    keep = [i for i, h in enumerate(header) if h != "channel"]
    (src / "contacts.csv").write_text(
        "\n".join(",".join(r.split(",")[i] for i in keep) for r in rows) + "\n", encoding="utf-8")
    runs = tmp_path / "runs"
    code = main(["daily", "--source", str(src), "--out", str(runs), "--as-of", DAY])
    assert code == 1
    err = capsys.readouterr().err
    assert "contacts.csv: could not be loaded: contacts.csv: missing columns channel" in err
    assert "contacts.csv: 25 source rows but 0 accounted for" in err
    assert not (runs / DAY).exists()


def test_a_missing_source_file_fails_the_check(tmp_path):
    src = _source(tmp_path)
    (src / "stages.csv").unlink()
    result = daily_job.run(src, tmp_path / "runs", AS_OF)
    assert not result.ok
    assert result.failures()[0].startswith("stages.csv: could not be loaded:")
    assert result.failures()[0].endswith("stages.csv does not exist")


# ---- the command -----------------------------------------------------------

def test_daily_command_prints_the_reconciliation_and_publishes(tmp_path, capsys):
    runs = tmp_path / "runs"
    assert main(["daily", "--out", str(runs), "--as-of", DAY]) == 0
    out = capsys.readouterr().out
    assert "partners.csv: 12 source rows = 12 loaded + 0 merged + 0 rejected; 12 in partners: ok" in out
    assert "8 follow-ups due on 2026-12-04" in out
    assert (runs / DAY / daily_job.DIGEST).exists()


def test_daily_command_refuses_a_window_below_one(tmp_path, capsys):
    assert main(["daily", "--out", str(tmp_path), "--as-of", DAY, "--window", "0"]) == 1
    assert "--window must be at least 1 day" in capsys.readouterr().err


def test_csv_artifacts_quote_formula_like_cells(tmp_path):
    src = _source(tmp_path)
    _append(src / "partners.csv", '"=HYPERLINK(""http://bad.example"")",bad.example,other,,,'
                                  "no,no,kb,2026-11-30,")
    # Researched Monday 30 November, wait 2 business days: due 2 December, in the queue.
    _append(src / "stages.csv", "bad.example,identified,2026-11-27,")
    _append(src / "stages.csv", "bad.example,researched,2026-11-30,")
    out = daily_job.run(src, tmp_path / "runs", AS_OF).published
    names = [r["partner"] for r in _read_csv(out / daily_job.FOLLOWUPS_CSV)]
    assert "'=HYPERLINK(\"http://bad.example\")" in names
