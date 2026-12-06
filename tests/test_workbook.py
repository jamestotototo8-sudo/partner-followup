"""The weekly Excel workbook, opened with openpyxl and checked cell by cell.

Expected values are worked by hand from data/demo/*.csv (invented partners,
illustrative only) for a report dated Friday 4 December 2026. Holidays from
followups.toml that matter here: 11 November (Veterans Day) and 26 November
(Thanksgiving).

Follow-ups sheet, three rows checked:

    Kestrel Launch Lab (owner kb, contacted, fit 50): last contact Wednesday
    11-11 by LinkedIn. Wait 5 business days: 12, 13, 16, 17, 18 -> due 11-18.
    Overdue business days 11-19 to 12-04 without 11-26: 11. Calendar days
    since the contact: 19 in November + 4 = 23. Most overdue, so first row.

    Summit Student Ventures (jr, contacted, fit 52): replied 12-01 while still
    'contacted', so due that day; overdue 12-02, 12-03, 12-04 = 3.

    Cedar and Pine Workspace (jr, researched, fit 35): researched Monday 11-30,
    no contact; wait 2 business days -> due 12-02; overdue 2. Last of the 8
    rows (ties on overdue days keep the queue's order).

Pipeline metrics sheet: the contacted -> responded row and the contacted time
row are the ones worked in tests/test_api_metrics.py (naive 5 of 9, matured
4 of 6; naive median 6, mean 9.5, Kaplan-Meier median 11). proposal -> won:
Harborview and Northgate entered proposal, Harborview won: 1 of 2 naive.
Matured by 11-04: only Harborview (11-03); it won 11-20, 17 days later: 1 of 1.
"""

import io
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from partner_followup import workbook
from partner_followup.api import create_app
from partner_followup.cli import main
from partner_followup.db import connect
from partner_followup.importer import import_folder

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
AS_OF = "2026-12-04"
HYPERLINK = '=HYPERLINK("http://bad.example","open")'


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "demo.db"
    assert main(["seed", "--db", str(path), "--folder", str(DEMO)]) == 0
    return path


@pytest.fixture
def book(db, tmp_path, capsys):
    out = tmp_path / "weekly.xlsx"
    assert main(["weekly", "--db", str(db), "--as-of", AS_OF, "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "8 follow-ups due on 2026-12-04" in printed
    assert "illustrative only" in printed
    return load_workbook(out)


def row_values(ws, row: int) -> list:
    return [c.value for c in ws[row]]


def find_row(ws, first_cell: str) -> int:
    for row in range(1, ws.max_row + 1):
        if ws.cell(row=row, column=1).value == first_cell:
            return row
    raise AssertionError(f"no row starting with {first_cell!r} in {ws.title}")


def test_sheet_names(book):
    assert book.sheetnames == ["Follow-ups", "Pipeline metrics"]


def test_both_sheets_labelled_illustrative(book):
    for ws in book:
        assert ws["A2"].value == "Invented demo data: every figure in this workbook is illustrative only."


def test_followup_headers_and_count(book):
    ws = book["Follow-ups"]
    assert ws["A1"].value == "Follow-up queue on 2026-12-04: 8 partners due or overdue"
    assert row_values(ws, 4) == ["Partner", "Owner", "Stage", "Fit score", "Due on",
                                 "Business days overdue", "Last contact",
                                 "Days since last contact", "Why it is due"]
    assert ws.max_row == 4 + 8
    assert ws.freeze_panes == "A5"
    assert ws.auto_filter.ref == "A4:I12"


def test_followup_rows_worked_by_hand(book):
    ws = book["Follow-ups"]
    first = row_values(ws, 5)
    assert first[:8] == ["Kestrel Launch Lab", "kb", "contacted", 50, datetime(2026, 11, 18), 11,
                         datetime(2026, 11, 11), 23]
    assert first[8].startswith("no reply yet; send a follow-up")
    assert ws["E5"].number_format == "yyyy-mm-dd"

    summit = row_values(ws, find_row(ws, "Summit Student Ventures"))
    assert summit[1:6] == ["jr", "contacted", 52, datetime(2026, 12, 1), 3]
    assert "stage is still 'contacted'" in summit[8]

    last = row_values(ws, 12)
    assert last[:8] == ["Cedar and Pine Workspace", "jr", "researched", 35, datetime(2026, 12, 2), 2,
                        None, None]


def test_metrics_headers(book):
    ws = book["Pipeline metrics"]
    assert ws["A1"].value.startswith("Pipeline metrics as of 2026-12-04")
    assert row_values(ws, 4) == ["Step", "Entered", "Moved on", "Still in stage", "Naive conversion",
                                 "Matured", "Moved on within window", "Censoring-aware conversion"]
    stage_header = find_row(ws, "Stage")
    assert row_values(ws, stage_header) == [
        "Stage", "Finished stays", "Open stays", "Naive median days", "Naive mean days",
        "All stays", "Censored", "Kaplan-Meier median days"]
    rr = find_row(ws, "Partners written to")
    assert row_values(ws, rr)[:3] == ["Partners written to", "Replied afterwards", "Response rate"]


def test_metrics_conversion_side_by_side(book):
    ws = book["Pipeline metrics"]
    contacted = row_values(ws, find_row(ws, "contacted -> responded"))
    assert contacted[:4] == ["contacted -> responded", 9, 5, 3]
    assert contacted[4] == pytest.approx(5 / 9)
    assert contacted[5:7] == [6, 4]
    assert contacted[7] == pytest.approx(4 / 6)

    won_row = find_row(ws, "proposal -> won")
    assert row_values(ws, won_row) == ["proposal -> won", 2, 1, 1, 0.5, 1, 1, 1]
    assert ws.cell(row=won_row, column=5).number_format == "0.0%"
    assert ws.cell(row=won_row, column=8).number_format == "0.0%"


def test_metrics_time_in_stage_side_by_side(book):
    ws = book["Pipeline metrics"]
    contacted_row = find_row(ws, "contacted")
    assert row_values(ws, contacted_row) == ["contacted", 6, 3, 6, 9.5, 9, 3, 11]
    # Brightline is still parked: no finished stay, so no naive median, and the
    # Kaplan-Meier median is not reached.
    assert row_values(ws, find_row(ws, "parked")) == ["parked", 0, 1, None, None, 1, 1, "not reached"]


def test_metrics_response_rate(book):
    ws = book["Pipeline metrics"]
    values = row_values(ws, find_row(ws, "Partners written to") + 1)
    assert values[:2] == [9, 6]
    assert values[2] == pytest.approx(6 / 9)


def test_workbook_matches_metrics_endpoint(db, book):
    # One source for both: every conversion row in the sheet equals GET /metrics.
    body = TestClient(create_app(db)).get("/metrics", params={"as_of": AS_OF}).json()
    ws = book["Pipeline metrics"]
    for i, step in enumerate(body["conversion"]):
        n, c = step["naive"], step["censoring_aware"]
        assert row_values(ws, 5 + i) == [f"{step['from_stage']} -> {step['to_stage']}",
                                         n["entered"], n["moved_on"], n["still_in_stage"],
                                         n["conversion"], c["matured"], c["converted_in_window"],
                                         c["conversion"]]


def test_download_from_api(db):
    r = TestClient(create_app(db)).get("/export/weekly.xlsx", params={"as_of": AS_OF})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert 'filename="weekly-2026-12-04.xlsx"' in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Follow-ups", "Pipeline metrics"]
    assert wb["Follow-ups"]["A5"].value == "Kestrel Launch Lab"
    assert wb.properties.created == datetime(2026, 12, 4)


def test_api_refuses_bad_window(db):
    client = TestClient(create_app(db))
    assert client.get("/export/weekly.xlsx", params={"as_of": AS_OF, "window": 0}).status_code == 422


def test_csv_exports_still_served(db):
    # The workbook route sits next to /export/{file}; the CSV files must still resolve.
    r = TestClient(create_app(db)).get("/export/partners.csv")
    assert r.status_code == 200 and r.text.startswith("name,domain")


def test_formula_like_text_stored_as_text(tmp_path):
    conn = connect()
    import_folder(conn, DEMO)
    conn.execute("UPDATE partners SET name = ? WHERE domain = 'kestrel-launch.example'", (HYPERLINK,))
    conn.commit()
    out = workbook.write(workbook.build(conn, date(2026, 12, 4)), tmp_path / "w.xlsx")
    cell = load_workbook(out)["Follow-ups"]["A5"]
    assert cell.value == HYPERLINK
    assert cell.data_type == "s"  # a formula would load as data_type "f"


def test_real_data_not_labelled_illustrative(tmp_path):
    conn = connect()
    import_folder(conn, DEMO)
    conn.execute("UPDATE partners SET domain = 'kestrel.org' WHERE domain = 'kestrel-launch.example'")
    conn.commit()
    wb = workbook.build(conn, date(2026, 12, 4))
    assert wb["Follow-ups"]["A2"].value == "Nothing here sends email; each row is for a person to act on."
    assert not workbook.is_invented(connect())  # an empty database is not demo data either


def test_empty_database(tmp_path):
    wb = workbook.build(connect(), date(2026, 12, 4))
    assert wb["Follow-ups"]["A1"].value == "Follow-up queue on 2026-12-04: 0 partners due or overdue"
    assert wb["Follow-ups"].max_row == 4
    assert wb["Pipeline metrics"]["E5"].value is None


def test_cli_needs_existing_db(tmp_path, capsys):
    assert main(["weekly", "--db", str(tmp_path / "missing.db"), "--as-of", AS_OF]) == 1
    assert "run seed first" in capsys.readouterr().err


def test_window_must_be_positive():
    with pytest.raises(ValueError):
        workbook.build(connect(), date(2026, 12, 4), window_days=0)
