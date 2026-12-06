"""The README's CI badge and Results section.

The badge must point at ci.yml on main. Every block in Results must name its data set,
its command and the date it was run, matching the index table at the top of the
section. The tables quoted from the invented demo data and the committed BPI sample
are checked against what the commands print when run here.
"""

import json
import re
from pathlib import Path

import pytest

from partner_followup.cli import main

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
DATA_SETS = {"Real BPI 2017": "real BPI 2017", "Invented demo": "invented demo",
             "Invented test history": "invented test history"}


def flat(text: str) -> str:
    return " ".join(text.split())


def results() -> str:
    start = README.index("## Results\n")
    return README[start:README.index("\n## ", start + 1)]


def index_rows() -> list[list[str]]:
    lines = results().split("| Block | Data set | Command | Run on |\n|---|---|---|---|\n")[1]
    rows = []
    for line in lines.splitlines():
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def blocks() -> dict[str, str]:
    parts = re.split(r"^### (.+)$", results(), flags=re.M)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def table(text: str, header: str) -> list[list[str]]:
    """Rows of the markdown table that starts with the given header line."""
    after = text.split(header + "\n")[1].splitlines()[1:]
    rows = []
    for line in after:
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


# ---- the badge ---------------------------------------------------------------------

def test_badge_points_at_ci_on_main():
    badge = ("[![CI](https://github.com/jamestotototo8-sudo/partner-followup/actions/workflows/"
             "ci.yml/badge.svg?branch=main)](https://github.com/jamestotototo8-sudo/partner-followup/"
             "actions/workflows/ci.yml?query=branch%3Amain)")
    assert README.splitlines()[2] == badge
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert re.search(r"^on:\n  push:\n  pull_request:\n", ci, re.M)
    assert "python -m pytest -q" in ci


# ---- every block names its data set, command and date ---------------------------------

def test_index_table_lists_every_block_in_order():
    assert [r[0] for r in index_rows()] == list(blocks())
    assert len(index_rows()) == 11


@pytest.mark.parametrize("row", index_rows(), ids=lambda r: r[0])
def test_each_block_has_its_data_set_command_and_date(row):
    name, data_set, command, run_on = row
    body = flat(blocks()[name])
    assert data_set in DATA_SETS
    assert body.startswith(f"Data set: {DATA_SETS[data_set]}")
    assert re.fullmatch(r"`python [^`]+`", command)
    assert "Command: " in body and command in body
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_on)
    assert f"Run on: {run_on}" in body


def test_demo_figures_are_labelled_illustrative_and_bpi_as_loans():
    for name, data_set, *_ in index_rows():
        body = flat(blocks()[name])
        if data_set == "Invented demo":
            assert "illustrative only" in body, name
    assert "loan applications, not partnerships" in flat(blocks()["Replay: naive against censoring-aware, sample and full log"])


def test_no_placeholder_for_unmeasured_results():
    low = README.lower()
    for phrase in ("not measured", "not yet the replay", "to be measured", "tbd"):
        assert phrase not in low


# ---- the quoted figures come out of the commands ---------------------------------------

@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    db = tmp_path_factory.mktemp("demo") / "demo.db"
    assert main(["seed", "--db", str(db)]) == 0
    return db


def run(capsys, *args) -> str:
    capsys.readouterr()
    assert main(list(args)) == 0
    return capsys.readouterr().out


def test_follow_up_queue_block(demo_db, capsys):
    out = run(capsys, "followups", "--db", str(demo_db), "--as-of", "2026-12-04")
    assert out.splitlines()[0] == "Follow-ups due on 2026-12-04: 8"
    assert out.splitlines()[1].startswith(
        "- Kestrel Launch Lab [contacted, fit 50] due 2026-11-18, 11 business days overdue")
    assert "8 partners due or overdue on 2026-12-04" in flat(blocks()["Follow-up queue"])


def test_metrics_tables_match_the_command(demo_db, capsys):
    data = json.loads(run(capsys, "metrics", "--db", str(demo_db), "--as-of", "2026-12-04", "--json"))
    naive = {f"{r['from_stage']} -> {r['to_stage']}": r for r in data["conversion"]}
    readme_naive = table(blocks()["Naive pipeline metrics"],
                         "| Step | Entered | Moved on | Still in stage | Conversion |")
    assert len(readme_naive) == len(naive) == 6
    for step, entered, moved, still, conv in readme_naive:
        r = naive[step]
        assert [int(entered), int(moved), int(still)] == [r["entered"], r["moved_on"], r["still_in_stage"]]
        assert conv == f"{100 * r['moved_on'] / r['entered']:.1f}%"

    aware = data["censoring_aware"]
    assert (aware["as_of"], aware["window_days"]) == ("2026-12-04", 30)
    matured = {f"{r['from_stage']} -> {r['to_stage']}": r for r in aware["matured_conversion"]}
    readme_matured = table(blocks()["Censoring-aware metrics"],
                           "| Step | Entered | Matured (entered by 4 Nov) | Moved on within 30 days "
                           "| Matured conversion | Naive |")
    assert len(readme_matured) == 6
    for step, entered, mat, moved, conv, _naive in readme_matured:
        r = matured[step]
        assert [int(entered), int(mat), int(moved)] == [r["entered"], r["matured"], r["converted_in_window"]]
        assert conv == f"{100 * r['converted_in_window'] / r['matured']:.1f}%"

    km = {r["stage"]: r for r in aware["km_time_in_stage"]}
    readme_km = table(blocks()["Censoring-aware metrics"],
                      "| Stage | Stays | Finished | Still open (censored) | Kaplan-Meier median days "
                      "| Naive median days |")
    assert len(readme_km) == 7
    for stage, stays, finished, censored, median, _naive in readme_km:
        r = km[stage]
        assert [int(stays), int(finished), int(censored)] == [r["stays"], r["finished"], r["censored"]]
        expected = "not reached" if r["km_median_days"] is None else f"{r['km_median_days']:g}"
        assert median == expected


def test_sample_bpi_figures_match_the_command(capsys):
    out = json.loads(run(capsys, "bpi-stages", "--json"))
    rows = {r[0]: r[1] for r in table(blocks()["BPI 2017 statuses mapped onto stages"],
                                     "| | Sample | Full log |")}
    assert rows["Applications"] == str(sum(out["outcomes"].values())) == "651"
    assert rows["Won (`A_Pending`)"] == str(out["outcomes"]["won"])
    assert rows["Lost (`A_Denied` or `A_Cancelled`)"] == str(out["outcomes"]["lost"])
    assert rows["Open when the log ends"] == str(out["outcomes"]["open"])
    oc = out["offer_cancellations"]
    assert f"On the sample it is {oc['with_that_gap']} of {oc['cancelled_from_offer']}." in \
        flat(blocks()["BPI 2017 statuses mapped onto stages"])


def test_reconciliation_table_matches_the_manifest():
    manifest = json.loads((ROOT / "data" / "extract" / "bpi2017_manifest.json").read_text())
    rows = {r[0]: r[1] for r in table(blocks()["Real data reconciliation"], "| | Count |")}
    assert rows["Applications (cases) in the BPI 2017 log"] == f"{manifest['cases_in_log']:,}"
    assert rows["Application-status events parsed"] == f"{manifest['application_events']:,}"
    assert rows["Cases in the committed sample (case number divisible by 50)"] == f"{manifest['sample_cases']:,}"
    assert rows["Events in the committed sample"] == f"{manifest['sample_events']:,}"
    assert manifest["retrieved_on"] == index_rows()[0][3]
