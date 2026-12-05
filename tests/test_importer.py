from pathlib import Path

import pytest

from partner_followup.db import connect
from partner_followup.importer import import_folder, import_partners, import_stages

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
HEADER = "name,domain,category,region,audience_size,has_partner_program,warm_intro,owner,created_on,tags\n"


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_demo_folder_loads_without_rejections():
    conn = connect()
    reports = import_folder(conn, DEMO)
    assert [r.rejected for r in reports] == [[], [], []]
    # counts are the data rows in each demo file
    assert [r.inserted for r in reports] == [12, 46, 25]
    assert conn.execute("SELECT COUNT(*) FROM partners").fetchone()[0] == 12


def test_importing_twice_creates_no_duplicates():
    conn = connect()
    import_folder(conn, DEMO)
    again = import_folder(conn, DEMO)
    assert [r.inserted for r in again] == [0, 0, 0]
    assert [r.unchanged for r in again] == [12, 46, 25]
    assert conn.execute("SELECT COUNT(*) FROM stage_events").fetchone()[0] == 46
    assert conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] == 25


def test_changed_row_updates_in_place_and_domain_case_is_ignored(tmp_path):
    conn = connect()
    import_partners(conn, _write(tmp_path, "a.csv", HEADER +
                                 "Acme Club,acme.example,media,Boston,100,no,no,kb,2026-01-05,b2b\n"))
    report = import_partners(conn, _write(tmp_path, "b.csv", HEADER +
                                          "Acme Club,ACME.example,media,Boston,300,no,no,kb,2026-01-05,b2b;fintech\n"))
    assert (report.inserted, report.updated) == (0, 1)
    row = conn.execute("SELECT audience_size FROM partners").fetchone()
    assert row[0] == 300
    tags = [r[0] for r in conn.execute("SELECT tag FROM partner_tags ORDER BY tag")]
    assert tags == ["b2b", "fintech"]


def test_bad_rows_are_rejected_with_row_number_and_reason(tmp_path):
    text = HEADER + "\n".join([
        "Good,good.example,media,,,,,,2026-01-05,",          # row 2
        ",blank-name.example,media,,,,,,2026-01-05,",        # row 3
        "Bad Domain,not a domain,media,,,,,,2026-01-05,",    # row 4
        "Bad Size,size.example,media,,lots,,,,2026-01-05,",  # row 5
        "Bad Date,date.example,media,,,,,,05/01/2026,",      # row 6
        "Bad Flag,flag.example,media,,,maybe,,,2026-01-05,", # row 7
    ]) + "\n"
    report = import_partners(connect(), _write(tmp_path, "p.csv", text))
    assert report.rows == 6 and report.inserted == 1
    reasons = dict(report.rejected)
    assert sorted(reasons) == [3, 4, 5, 6, 7]
    assert reasons[3] == "name is blank"
    assert "not a web domain" in reasons[4]
    assert "not a whole number" in reasons[5]
    assert "YYYY-MM-DD" in reasons[6]
    assert "yes or no" in reasons[7]


def test_illegal_stage_rows_are_rejected(tmp_path):
    conn = connect()
    import_partners(conn, _write(tmp_path, "p.csv", HEADER + "A,a.example,media,,,,,,2026-01-05,\n"))
    stages = _write(tmp_path, "s.csv", "domain,stage,entered_on,reason\n"
                    "a.example,identified,2026-01-05,\n"
                    "a.example,won,2026-01-06,\n"
                    "a.example,lost,2026-01-07,\n"
                    "missing.example,identified,2026-01-05,\n")
    report = import_stages(conn, stages)
    assert report.inserted == 1
    reasons = dict(report.rejected)
    assert "cannot move from 'identified' to 'won'" in reasons[3]
    assert "needs a reason" in reasons[4]
    assert "import partners first" in reasons[5]


def test_missing_column_stops_the_file(tmp_path):
    with pytest.raises(ValueError, match="missing columns"):
        import_partners(connect(), _write(tmp_path, "p.csv", "name,domain\nA,a.example\n"))
