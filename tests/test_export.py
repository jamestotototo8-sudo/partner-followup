"""CSV export: the import format, formula-injection protection and the round trip.

The demo folder holds 12 partners, 46 stage moves and 25 contacts (the data
rows of data/demo/*.csv), and none of its cells starts with = + - @, so the
exported demo files carry no quotes at all.
"""

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partner_followup.api import create_app
from partner_followup.cli import main
from partner_followup.db import connect
from partner_followup.export import export_folder, neutralise, to_csv
from partner_followup.importer import import_folder, unquote_cell

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
HYPERLINK = '=HYPERLINK("http://bad.example","open")'


def snapshot(conn) -> dict:
    """Every record keyed by the partner's domain instead of row ids, so two
    databases loaded in different ways can be compared."""
    return {
        "partners": [tuple(r) for r in conn.execute(
            "SELECT partner_key, name, domain, category, region, audience_size, has_partner_program,"
            " warm_intro, owner, created_on FROM partners ORDER BY partner_key")],
        "tags": [tuple(r) for r in conn.execute(
            "SELECT p.partner_key, t.tag FROM partner_tags t JOIN partners p ON p.id = t.partner_id"
            " ORDER BY 1, 2")],
        "stages": [tuple(r) for r in conn.execute(
            "SELECT p.partner_key, s.stage, s.entered_on, s.reason FROM stage_events s"
            " JOIN partners p ON p.id = s.partner_id ORDER BY 1, 3, 2")],
        "contacts": [tuple(r) for r in conn.execute(
            "SELECT p.partner_key, c.contacted_on, c.channel, c.direction, c.summary FROM contacts c"
            " JOIN partners p ON p.id = c.partner_id ORDER BY 1, 2, 3, 4, 5")],
    }


def round_trip(conn, tmp_path):
    """Export conn to a folder, import that folder into a new database, return both."""
    out = tmp_path / "export"
    export_folder(conn, out)
    fresh = connect()
    reports = import_folder(fresh, out)
    return fresh, reports, out


@pytest.mark.parametrize("value, expected", [
    ("=1+1", "'=1+1"),
    ("+44 20 7946 0000", "'+44 20 7946 0000"),
    ("-5 from last week", "'-5 from last week"),
    ("@channel please read", "'@channel please read"),
    ("\t=cmd", "'\t=cmd"),
    ("\r=cmd", "'\r=cmd"),
    ("'90s Club", "''90s Club"),          # a leading quote is doubled so the import can undo exactly one
    ("intro through a mutual contact", "intro through a mutual contact"),
    ("a=b", "a=b"),                      # only the first character matters
    ("", ""),
])
def test_neutralise_quotes_only_cells_a_spreadsheet_would_run(value, expected):
    assert neutralise(value) == expected


@pytest.mark.parametrize("value", ["=1+1", "+1", "-", "@x", "\t=x", "'90s Club", "''", "plain"])
def test_import_undoes_exactly_what_export_added(value):
    assert unquote_cell(neutralise(value)) == value


def test_import_keeps_an_apostrophe_typed_in_a_sheet():
    # A quote in front of an ordinary letter was not added by the export, so it stays.
    assert unquote_cell("'90s Club") == "'90s Club"
    assert unquote_cell("'") == "'"


def test_demo_data_survives_export_then_import_unchanged(tmp_path):
    conn = connect()
    import_folder(conn, DEMO)
    fresh, reports, out = round_trip(conn, tmp_path)

    assert [(r.rows, r.inserted, len(r.rejected)) for r in reports] == [(12, 12, 0), (46, 46, 0), (25, 25, 0)]
    assert snapshot(fresh) == snapshot(conn)
    # Exporting the re-imported database gives byte-for-byte the same files.
    for table in ("partners", "stages", "contacts"):
        assert to_csv(fresh, table) == to_csv(conn, table)
    # Stage and contact files come out exactly as the hand-written demo files;
    # the partner file differs only in tag order, which the export sorts.
    assert (out / "stages.csv").read_text() == (DEMO / "stages.csv").read_text()
    assert (out / "contacts.csv").read_text() == (DEMO / "contacts.csv").read_text()
    assert "'" not in (out / "partners.csv").read_text()


def test_reimporting_an_export_into_the_same_database_changes_nothing(tmp_path):
    conn = connect()
    import_folder(conn, DEMO)
    export_folder(conn, tmp_path)
    reports = import_folder(conn, tmp_path)
    assert [r.unchanged for r in reports] == [12, 46, 25]
    assert [r.inserted + r.updated for r in reports] == [0, 0, 0]


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    return TestClient(create_app(db)), db


def test_hyperlink_in_a_contact_summary_is_neutralised_and_comes_back_intact(client, tmp_path):
    api, db = client
    r = api.post("/partners/10/contacts", json={
        "contacted_on": "2026-12-04", "channel": "email", "direction": "in", "summary": HYPERLINK})
    assert r.status_code == 201

    r = api.get("/export/contacts.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="contacts.csv"'
    # On disk the cell is CSV-quoted because it holds commas and double quotes;
    # inside the quotes it starts with ', not =.
    assert '"\'=HYPERLINK(""http://bad.example"",""open"")"' in r.text
    rows = list(csv.reader(io.StringIO(r.text)))
    assert len(rows) == 1 + 26
    assert ["kestrel-launch.example", "2026-12-04", "email", "in", "'" + HYPERLINK] in rows
    assert not any(cell.startswith(("=", "+", "-", "@")) for row in rows for cell in row)

    # Importing the exported files gives the original summary, without the quote.
    fresh, reports, _ = round_trip(connect(db), tmp_path)
    assert all(not r.rejected for r in reports)
    assert fresh.execute("SELECT summary FROM contacts WHERE contacted_on = '2026-12-04'").fetchone()[0] == HYPERLINK
    assert snapshot(fresh) == snapshot(connect(db))


def test_formula_like_partner_fields_and_tags_round_trip(client, tmp_path):
    api, db = client
    r = api.post("/partners", json={
        "name": "+1 Founders Club", "domain": "plus-one.example", "category": "media",
        "region": "-", "owner": "@kb", "created_on": "2026-12-04", "tags": ["=sum(a1)", "fintech"]})
    assert r.status_code == 201
    row = next(row for row in csv.reader(io.StringIO(api.get("/export/partners.csv").text))
               if row[1] == "plus-one.example")
    # tags are sorted: "=sum(a1)" sorts before "fintech", so the cell starts with =
    assert row == ["'+1 Founders Club", "plus-one.example", "media", "'-", "", "no", "no", "'@kb",
                   "2026-12-04", "'=sum(a1);fintech"]
    fresh, _, _ = round_trip(connect(db), tmp_path)
    assert snapshot(fresh) == snapshot(connect(db))


def test_stage_reasons_are_exported(client):
    api, _ = client
    rows = list(csv.DictReader(io.StringIO(api.get("/export/stages.csv").text)))
    assert len(rows) == 46
    lost = [r for r in rows if r["stage"] in ("lost", "parked")]
    assert lost and all(r["reason"] for r in lost)


def test_unknown_export_file_is_refused(client):
    api, _ = client
    assert api.get("/export/tasks.csv").status_code == 422


def test_cli_export_writes_three_files(tmp_path, capsys):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    capsys.readouterr()
    out = tmp_path / "sheet"
    assert main(["export", "--db", str(db), "--folder", str(out)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed == [f"{out / 'partners.csv'}: 12 rows", f"{out / 'stages.csv'}: 46 rows",
                       f"{out / 'contacts.csv'}: 25 rows"]
    assert sorted(p.name for p in out.iterdir()) == ["contacts.csv", "partners.csv", "stages.csv"]


def test_cli_export_refuses_a_missing_database(tmp_path):
    assert main(["export", "--db", str(tmp_path / "none.db"), "--folder", str(tmp_path / "x")]) == 1
    assert not (tmp_path / "x").exists()
