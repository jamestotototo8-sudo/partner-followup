"""The README's "What I learned" and "Next steps" sections against the code.

Every number in "What I learned" is read back from the command or results file it came
from, and every statement about how the code behaves is tried on the code. "Next steps"
must describe things that are not built yet, so the facts it gives about today's code
(no author column, no sign-in, 2026 holidays only, a hand-written points rule, a
--window option on the replay script) are checked to still be true.
"""

import json
import re
import sqlite3
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from openpyxl import Workbook

from partner_followup import workbook
from partner_followup.cli import main
from partner_followup.db import connect
from partner_followup.export import neutralise
from partner_followup.importer import unquote_cell
from partner_followup.pipeline import ALLOWED, IllegalTransition, check_move

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
SRC = ROOT / "src" / "partner_followup"


def flat(text: str) -> str:
    return " ".join(text.split())


def section(title: str) -> str:
    start = README.index(f"\n## {title}\n")
    return flat(README[start:README.index("\n## ", start + 1)])


LEARNED = section("What I learned")
NEXT = section("Next steps")


def test_sections_sit_between_limitations_and_how_this_was_built():
    order = [m.group(1) for m in re.finditer(r"^## (.+)$", README, re.M)]
    i = order.index("Limitations")
    assert order[i:i + 4] == ["Limitations", "What I learned", "Next steps", "How this was built"]


def test_next_steps_say_they_are_not_built():
    assert "These are not built." in NEXT
    for topic in ("Multi-user access", "Calendar integration",
                  "Learning the fit-score weights once real outcomes exist"):
        assert f"**{topic}.**" in NEXT


def test_no_hype_or_emoji():
    for text in (LEARNED, NEXT):
        assert all(ord(ch) < 0x2000 for ch in text)
        low = text.lower()
        for word in ("revolutionary", "cutting-edge", "seamless", "powerful", "blazing"):
            assert word not in low


# ---- What I learned: the numbers ------------------------------------------------

def replay_md(name: str) -> str:
    return (ROOT / "results" / f"{name}.md").read_text(encoding="utf-8")


def test_full_log_january_miss_matches_results():
    # Naive 45.2%, later 69.7%: 69.7 - 45.2 = 24.5 points.
    row = "| 2016-01-31 | offer_sent -> validating | 2026 | 45.2% | - | 69.7% | 24.5 | - | - |"
    assert row in replay_md("replay_full")
    assert "naive `offer_sent -> validating` conversion was 45.2% against 69.7% later, " \
           "a 24.5-point miss" in LEARNED


def test_closer_counts_match_results():
    full, sample = replay_md("replay_full"), replay_md("replay_sample")
    assert "| Conversion (matured cohort vs naive) | 12 | 12 | 0 | 0 | 0 |" in full
    assert "| Conversion (matured cohort vs naive) | 12 | 11 | 0 | 0 | 1 |" in sample
    assert "| conversion | validating -> won | 8 | 3 | 0 | 1 |" in full
    assert "closer to the later outcome at 12 of 12 month ends on the full log " \
           "(all 11 compared cutoffs on the sample)" in LEARNED
    assert "on `validating -> won` naive was closer at 3 of 11 cutoffs" in LEARNED


def test_demo_contacted_medians_come_from_the_command(tmp_path, capsys):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db)]) == 0
    capsys.readouterr()
    assert main(["metrics", "--db", str(db), "--as-of", "2026-12-04", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)

    naive = next(r for r in data["time_in_stage"] if r["stage"] == "contacted")
    km = next(r for r in data["censoring_aware"]["km_time_in_stage"] if r["stage"] == "contacted")
    # Finished stays 3, 3, 5, 7, 11, 28 days: median (5 + 7) / 2 = 6.
    assert naive["median_days"] == 6
    # Open stays of 9, 15 and 30 days. Survival: 7/9 after day 3, 6/9 after day 5,
    # 5/9 after day 7, unchanged at day 9 (censored), 5/9 * 3/4 = 5/12 after day 11:
    # the first day at or below one half, so the median is 11.
    open_days = [t["day"] for t in km["table"] if t["censored"]]
    assert open_days == [9, 15, 30]
    assert km["km_median_days"] == 11
    assert "naive median in `contacted` is 6 days, while three partners still there " \
           "have waited 9, 15 and 30 days" in LEARNED
    assert "the demo `contacted` median becomes 11 days" in LEARNED


# ---- What I learned: the behaviour ----------------------------------------------

@pytest.mark.parametrize("table", ["stage_events", "followup_tasks"])
def test_history_tables_refuse_update_and_delete_at_the_database(table):
    # Plain SQL, as a database tool would send it, not through the app's functions.
    conn = connect()
    conn.execute("INSERT INTO partners (partner_key, name, domain, category, created_on) "
                 "VALUES ('a.example', 'A', 'a.example', 'media', '2026-01-01')")
    conn.execute("INSERT INTO stage_events (partner_id, stage, entered_on) "
                 "VALUES (1, 'identified', '2026-01-01')")
    conn.execute("INSERT INTO followup_tasks (partner_id, action, acted_on, due_on, "
                 "stage_event_id) VALUES (1, 'done', '2026-01-02', '2026-01-02', 1)")
    for sql in (f"UPDATE {table} SET partner_id = 1", f"DELETE FROM {table}"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute(sql)
    assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1
    assert "SQLite triggers that abort any UPDATE or DELETE" in LEARNED


def test_pipeline_rules_named_in_the_lesson():
    with pytest.raises(IllegalTransition, match="cannot move"):
        check_move("identified", "2026-01-01", "contacted", "2026-01-02", None)   # skipped stage
    with pytest.raises(IllegalTransition, match="before the previous"):
        check_move("identified", "2026-01-05", "researched", "2026-01-04", None)  # backdated
    with pytest.raises(IllegalTransition, match="needs a reason"):
        check_move("contacted", "2026-01-01", "lost", "2026-01-02", " ")
    assert ALLOWED["won"] == ALLOWED["lost"] == frozenset()
    assert "`won` and `lost` are final" in LEARNED


@pytest.mark.parametrize("value", ["=HYPERLINK(\"http://bad.example\",\"open\")",
                                   "+44 20 7946 0000", "-5", "@sum"])
def test_csv_quote_goes_out_and_comes_back(value):
    out = neutralise(value)
    assert out == "'" + value
    assert unquote_cell(out) == value
    assert 'a note starting "+44 20 ..." would lose its plus' in LEARNED


def test_openpyxl_needs_text_forced():
    ws = Workbook().active
    ws.cell(row=1, column=1, value="=1+1")
    assert ws.cell(row=1, column=1).data_type == "f"   # what openpyxl does by default
    workbook._put(ws, 2, 1, "=1+1")
    assert ws.cell(row=2, column=1).data_type == "s"   # what the workbook module does
    assert "openpyxl stores any text starting with `=` as a formula" in LEARNED


def test_bpi_mapping_lesson_points_at_data_md():
    data_md = (ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")
    assert "Incomplete" in data_md and "Validating" in data_md
    assert "[docs/DATA.md](docs/DATA.md)" in LEARNED


# ---- Next steps: today's code is as described -----------------------------------

def test_history_tables_have_no_author_column():
    conn = connect()
    for table in ("stage_events", "followup_tasks"):
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        assert not cols & {"author", "user", "user_id", "created_by"}
    assert "`owner` is a free-text field" in NEXT


def test_api_has_no_sign_in():
    api = (SRC / "api.py").read_text(encoding="utf-8")
    for word in ("OAuth2", "HTTPBearer", "HTTPBasic", "APIKeyHeader", "password"):
        assert word not in api
    assert "Today there are no logins" in NEXT


def test_holidays_are_2026_only():
    config = tomllib.loads((SRC / "followups.toml").read_text(encoding="utf-8"))
    holidays = config["calendar"]["holidays"]
    assert holidays and all(d.startswith("2026-") for d in holidays)
    assert "Holidays are a list of 2026 US federal dates" in NEXT


def test_fit_score_fields_listed_match_the_rule():
    rule = tomllib.loads((SRC / "fit_score.toml").read_text(encoding="utf-8"))
    assert set(rule) == {"category", "audience", "warm_intro", "partner_program", "region", "tags"}
    assert ("category, audience size, warm introduction, partner programme, region, tags"
            in NEXT)


def test_replay_script_takes_a_window():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "replay.py"), "--help"],
                         capture_output=True, text=True, check=True).stdout
    assert "--window" in out
    assert "`scripts/replay.py --window` already takes other values" in NEXT
