"""docs/WORKED_EXAMPLE.md against the code, on the invented demo data as of 2026-12-04.

The page works the "contacted" stage out by hand. These tests build the demo database
and check that the stays, the naive numbers, the matured cohort and every row of the
Kaplan-Meier table on the page are what the code produces, and that the README links
to the page.

Hand count, as on the page:

    ended stays  3 (Northgate) 3 (Orbit) 5 (Harborview) 7 (Pinecrest)
                 11 (Tidepool) 28 (Lumen, lost)
    open stays   9 (Summit) 15 (Quarry Street) 30 (Kestrel)
    naive conversion 5/9, naive median (5 + 7) / 2 = 6, mean 57 / 6 = 9.5
    matured: entered on or before 2026-11-04 -> 6 partners, 4 responded within 30 days
    KM: 7/9, 2/3, 5/9, 5/9, 5/12, 5/12, 5/24, 5/24 -> median 11
"""

import re
from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest

from partner_followup import censoring
from partner_followup.cli import main
from partner_followup.db import connect
from partner_followup.metrics import conversion, time_in_stage

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "docs" / "WORKED_EXAMPLE.md").read_text(encoding="utf-8")
AS_OF = date(2026, 12, 4)


def table(heading: str) -> list[list[str]]:
    """Body rows of the first markdown table after `heading`, as lists of cells."""
    after = PAGE.split(heading, 1)[1]
    block = []
    for line in after.splitlines():
        if line.startswith("|"):
            block.append(line)
        elif block:
            break
    assert block, heading
    return [[c.strip() for c in line.strip("|").split("|")] for line in block[2:]]


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    db = tmp_path_factory.mktemp("worked") / "demo.db"
    assert main(["seed", "--db", str(db)]) == 0
    return connect(db)


@pytest.fixture(scope="module")
def stays(conn):
    """Partner name -> (entered, next stage, next date, days, ended) for 'contacted'."""
    out = {}
    for r in conn.execute(
        "SELECT p.name, s.entered_on, s.next_stage, s.left_on FROM stage_spells s"
        " JOIN partners p ON p.id = s.partner_id WHERE s.stage = 'contacted'"
    ):
        entered = date.fromisoformat(r["entered_on"][:10])
        left = None if r["left_on"] is None else date.fromisoformat(r["left_on"][:10])
        ended = left is not None and left <= AS_OF
        days = ((left if ended else AS_OF) - entered).days
        out[r["name"]] = (entered.isoformat(), r["next_stage"],
                          None if left is None else left.isoformat(), days, ended)
    return out


def test_stay_table_matches_the_demo_data(stays):
    rows = table("## Step 1")
    assert len(rows) == len(stays) == 9
    for name, entered, nxt, days, kind in rows:
        e, stage, left, d, ended = stays[name]
        assert entered == e, name
        assert nxt == ("none" if stage is None else f"{stage} {left}"), name
        assert int(days) == d, name
        assert kind == ("ended" if ended else "open"), name


def test_stays_are_the_ones_kaplan_meier_uses(conn, stays):
    from_code = sorted((s.days, s.finished) for s in
                       censoring.stays_by_stage(conn, AS_OF)["contacted"])
    from_page = sorted((d, ended) for _, _, _, d, ended in stays.values())
    assert from_code == from_page == [(3, True), (3, True), (5, True), (7, True),
                                      (9, False), (11, True), (15, False),
                                      (28, True), (30, False)]


def test_naive_numbers(conn):
    step = next(r for r in conversion(conn) if r["from_stage"] == "contacted")
    assert (step["entered"], step["moved_on"], step["still_in_stage"]) == (9, 5, 3)
    assert f"{100 * step['conversion']:.1f}%" == "55.6%"
    assert "5 / 9 = **55.6%**" in PAGE
    time = next(r for r in time_in_stage(conn) if r["stage"] == "contacted")
    assert (time["finished_spells"], time["still_open"]) == (6, 3)
    assert time["median_days"] == 6 and time["mean_days"] == 9.5
    assert "(5 + 7) / 2 = **6 days**" in PAGE and "57 / 6 = 9.5" in PAGE


def test_matured_cohort_table(conn, stays):
    step = next(r for r in censoring.matured_conversion(conn, AS_OF, 30)
                if r["from_stage"] == "contacted")
    assert (step["entered"], step["matured"], step["converted_in_window"]) == (9, 6, 4)
    assert "4 / 6 = **66.7%**" in PAGE
    rows = table("## Step 3")
    short = {name.split()[0]: name for name in stays}
    short["Quarry"] = "Quarry Street Accelerator"
    matured = converted = 0
    for name, entered, is_matured, responded in rows:
        full = short[name.split()[0]]
        e = date.fromisoformat(stays[full][0])
        assert entered == e.isoformat(), name
        assert is_matured.startswith("yes") == ((AS_OF - e).days >= 30), name
        if is_matured.startswith("yes"):
            matured += 1
            # converted means reached 'responded' within 30 days of entering
            got = stays[full][1] == "responded" and stays[full][3] <= 30
            assert responded.startswith("yes") == got, name
            converted += got
        else:
            assert responded == "not judged", name
    assert (matured, converted) == (6, 4)


def test_kaplan_meier_table_row_by_row(conn):
    km = next(r for r in censoring.km_time_in_stage(conn, AS_OF) if r["stage"] == "contacted")
    assert km["km_median_days"] == 11
    code_rows = censoring.survival_table(censoring.stays_by_stage(conn, AS_OF)["contacted"])
    page_rows = table("## Step 4")
    assert len(page_rows) == len(code_rows) == 8
    for cells, r in zip(page_rows, code_rows):
        day, at_risk, ended, dropped, share = cells
        assert (int(day), int(at_risk)) == (r.day, r.at_risk)
        assert int(ended.split()[0]) == r.exits
        assert int(dropped.split()[0]) == r.censored
        # the exact fraction just before the decimal, e.g. "... = 5/12 = 0.417"
        exact = re.findall(r"(\d+)/(\d+)", share.split("=")[-2] if "=" in share else share)[-1]
        assert Fraction(int(exact[0]), int(exact[1])) == r.survival, day
        assert share.endswith(f"{float(r.survival):.3f}"), day
    assert "**11 days**, against the naive **6 days**" in PAGE


def test_command_output_quoted_on_the_page(tmp_path, capsys):
    db = str(tmp_path / "demo.db")
    assert main(["seed", "--db", db]) == 0
    capsys.readouterr()
    assert main(["metrics", "--db", db, "--as-of", "2026-12-04"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    quoted = re.findall(r"`(contacted[^`]*)`", " ".join(PAGE.split()))
    assert len(quoted) == 4
    for line in quoted:
        assert " ".join(line.split()) in out, line


def test_readme_links_the_page():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "(docs/WORKED_EXAMPLE.md)" in readme
