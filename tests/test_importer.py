from pathlib import Path

import pytest

from partner_followup.db import connect
from partner_followup.importer import (clean_domain, import_contacts, import_folder, import_partners,
                                       import_stages, name_key, normalise_domain)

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


@pytest.mark.parametrize("typed", [
    "acme.example",
    "ACME.example",
    "https://www.Acme.example/",
    "http://acme.example",
    "www.acme.example",
    "acme.example/",
    "https://acme.example/about/team?ref=sheet#top",
    "  HTTPS://WWW.ACME.EXAMPLE  ",
])
def test_domain_is_normalised(typed):
    assert clean_domain(typed) == "acme.example"


def test_www_is_kept_when_nothing_would_be_left():
    # 'www.example' minus 'www.' is 'example', which has no dot, so it is not stripped
    assert normalise_domain("www.example") == "www.example"
    assert clean_domain("www.example") == "www.example"


def test_url_form_merges_with_bare_domain(tmp_path):
    conn = connect()
    first = import_partners(conn, _write(tmp_path, "a.csv", HEADER +
                                         "Acme Club,acme.example,media,Boston,100,no,no,kb,2026-01-05,b2b\n"))
    second = import_partners(conn, _write(tmp_path, "b.csv", HEADER +
                                          "Acme Club,https://www.Acme.example/,media,Boston,100,no,no,kb,2026-01-05,b2b\n"))
    assert (first.inserted, second.inserted, second.unchanged) == (1, 0, 1)
    assert second.possible_duplicates == []
    rows = conn.execute("SELECT partner_key, domain FROM partners").fetchall()
    assert [tuple(r) for r in rows] == [("acme.example", "acme.example")]


def test_url_form_in_the_same_sheet_updates_the_first_row(tmp_path):
    conn = connect()
    report = import_partners(conn, _write(tmp_path, "p.csv", HEADER +
                                          "Acme Club,acme.example,media,Boston,100,no,no,kb,2026-01-05,\n"
                                          "Acme Club,https://www.acme.example/,media,Boston,250,no,no,kb,2026-01-05,\n"))
    assert (report.rows, report.inserted, report.updated) == (2, 1, 1)
    assert conn.execute("SELECT COUNT(*), MAX(audience_size) FROM partners").fetchone()[:] == (1, 250)


def test_stage_and_contact_rows_find_the_partner_by_url(tmp_path):
    conn = connect()
    import_partners(conn, _write(tmp_path, "p.csv", HEADER + "Acme Club,acme.example,media,,,,,,2026-01-05,\n"))
    stages = import_stages(conn, _write(tmp_path, "s.csv", "domain,stage,entered_on,reason\n"
                                        "https://www.acme.example/,identified,2026-01-05,\n"))
    contacts = import_contacts(conn, _write(tmp_path, "c.csv", "domain,contacted_on,channel,direction,summary\n"
                                            "www.ACME.example/contact,2026-01-06,email,out,first note\n"))
    assert (stages.inserted, contacts.inserted) == (1, 1)
    assert stages.rejected == [] and contacts.rejected == []


def test_name_key_drops_case_spaces_and_punctuation():
    assert name_key("Acme Club") == "acmeclub"
    assert name_key("ACME-Club.") == "acmeclub"
    assert name_key("  acme   club!") == "acmeclub"
    assert name_key("Acme Clubs") == "acmeclubs"
    assert name_key("---") == ""


def test_near_duplicate_names_are_reported_not_merged(tmp_path):
    conn = connect()
    report = import_partners(conn, _write(tmp_path, "p.csv", HEADER + "\n".join([
        "Acme Club,acme.example,media,Boston,100,no,no,kb,2026-01-05,",           # row 2
        "Beta Hub,beta.example,coworking,,,,,,2026-01-05,",                       # row 3
        "ACME-Club.,acmeclub.example,media,Boston,100,no,no,jr,2026-01-06,",      # row 4: same name key
        "Acme Clubs,acme-clubs.example,media,,,,,,2026-01-06,",                   # row 5: different key
    ]) + "\n"))
    assert (report.rows, report.inserted, report.rejected) == (4, 4, [])
    assert report.possible_duplicates == [
        (4, "ACME-Club.", "acmeclub.example", "Acme Club", "acme.example")]
    assert report.as_dict()["possible_duplicates"] == [
        {"row": 4, "name": "ACME-Club.", "domain": "acmeclub.example",
         "similar_name": "Acme Club", "similar_domain": "acme.example"}]
    # both records stay, each with its own domain
    assert conn.execute("SELECT COUNT(*) FROM partners").fetchone()[0] == 4


def test_near_duplicate_against_partner_already_on_file_is_reported_once(tmp_path):
    conn = connect()
    import_partners(conn, _write(tmp_path, "a.csv", HEADER + "Acme Club,acme.example,media,,,,,,2026-01-05,\n"))
    sheet = _write(tmp_path, "b.csv", HEADER +
                   "Acme Club,acme.example,media,,,,,,2026-01-05,\n"
                   "acme club,acme-club.example,media,,,,,,2026-01-05,\n")
    first = import_partners(conn, sheet)
    again = import_partners(conn, sheet)
    expected = [(3, "acme club", "acme-club.example", "Acme Club", "acme.example")]
    assert first.possible_duplicates == expected
    # on the re-import both are on file; row 2 now sees row 3's partner, and the pair is listed once
    assert again.possible_duplicates == [(2, "Acme Club", "acme.example", "acme club", "acme-club.example")]
    assert (again.inserted, again.unchanged) == (0, 2)


def test_renamed_partner_no_longer_matches_its_old_name(tmp_path):
    conn = connect()
    report = import_partners(conn, _write(tmp_path, "p.csv", HEADER +
                                          "Acme Club,acme.example,media,,,,,,2026-01-05,\n"
                                          "Zenith Club,acme.example,media,,,,,,2026-01-05,\n"
                                          "Acme Club,other.example,media,,,,,,2026-01-05,\n"))
    assert (report.inserted, report.updated) == (2, 1)
    assert report.possible_duplicates == []


def test_demo_data_has_no_possible_duplicates():
    reports = import_folder(connect(), DEMO)
    assert reports[0].possible_duplicates == []


# SQLite stores whole numbers in 8 bytes, so the largest it can hold is
# 2**63 - 1 = 9,223,372,036,854,775,807. One more used to raise OverflowError
# inside the INSERT, which stopped the whole file instead of rejecting one row.
BIGGEST = 2**63 - 1


def test_audience_too_large_to_store_is_one_rejected_row_not_a_crash(tmp_path):
    text = HEADER + "\n".join([
        "Good,good.example,media,,,,,,2026-01-05,",                             # row 2
        f"Too Big,big.example,media,,{BIGGEST + 1},,,,2026-01-05,",             # row 3
        "Pasted,pasted.example,media,,99999999999999999999,,,,2026-01-05,",     # row 4
        "After,after.example,media,,450,,,,2026-01-05,",                        # row 5
    ]) + "\n"
    conn = connect()
    report = import_partners(conn, _write(tmp_path, "p.csv", text))
    assert report.rows == 4 and report.inserted == 2
    assert report.rejected == [
        (3, "audience_size 9223372036854775808 is too large to store"),
        (4, "audience_size 99999999999999999999 is too large to store"),
    ]
    assert [r["partner_key"] for r in conn.execute(
        "SELECT partner_key FROM partners ORDER BY partner_key")] == ["after.example", "good.example"]


def test_largest_storable_audience_is_accepted_with_or_without_commas(tmp_path):
    text = HEADER + "\n".join([
        f"Edge,edge.example,media,,{BIGGEST},,,,2026-01-05,",
        'Commas,commas.example,media,,"9,223,372,036,854,775,807",,,,2026-01-05,',
    ]) + "\n"
    conn = connect()
    report = import_partners(conn, _write(tmp_path, "p.csv", text))
    assert report.rejected == [] and report.inserted == 2
    assert [r[0] for r in conn.execute("SELECT audience_size FROM partners")] == [BIGGEST, BIGGEST]
