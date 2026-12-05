"""Naive pipeline metrics, written as SQL views over the stage history.

"Naive" means the snapshot way most dashboards do it: count what the
database holds today and treat every partner still sitting in a stage as
if its story were finished. These are the numbers people quote, and the
censoring-aware versions in censoring.py are compared against them.

Views (created by db.connect on every database):

stage_spells
    One row per stage event: when the partner entered the stage, when it
    left (the date of its next stage event, found with LEAD over the
    partner's history) and where it went. left_on is NULL for the
    partner's latest event, so a spell still in progress is visible.

stage_conversion
    One row per step on the main line (identified -> researched, ...,
    proposal -> won). entered counts partners who ever entered the first
    stage; moved_on counts those of them who ever entered the second;
    conversion = moved_on / entered. Partners still in the first stage
    count as not converted: that is the naive part.

stage_time
    Days in each stage (calendar days, left_on minus entered_on) over the
    finished spells only, with the median and the mean. Spells still open
    are left out and only counted in still_open: also naive, since the
    long stays are the ones most likely to be unfinished.

response_rate
    Of partners with at least one outbound contact, the share with an
    inbound contact on or after their first outbound one. A message the
    partner sent before we ever wrote to them is not a response.
"""

from __future__ import annotations

import sqlite3

MAIN_LINE = ("identified", "researched", "contacted", "responded", "meeting", "proposal", "won")
# Stages a partner can leave; won and lost are final, so they have no time in stage.
TIMED_STAGES = MAIN_LINE[:-1] + ("parked",)


def views_sql(line: tuple[str, ...] = MAIN_LINE, timed: tuple[str, ...] = TIMED_STAGES) -> str:
    """The view definitions for a pipeline whose main line of stages is `line`.

    The partner pipeline is the default; the BPI 2017 replay passes its own
    stages (bpi_stages.BPI_LINE) so the same SQL measures both.
    """
    steps = ",\n        ".join(
        f"({i}, '{a}', '{b}')" for i, (a, b) in enumerate(zip(line, line[1:]), start=1)
    )
    timed_rows = ",\n        ".join(f"({i}, '{s}')" for i, s in enumerate(timed, start=1))
    return f"""
DROP VIEW IF EXISTS response_rate;
DROP VIEW IF EXISTS stage_time;
DROP VIEW IF EXISTS stage_conversion;
DROP VIEW IF EXISTS stage_spells;

CREATE VIEW stage_spells AS
SELECT
    partner_id,
    stage,
    entered_on,
    LEAD(entered_on) OVER (PARTITION BY partner_id ORDER BY entered_on, id) AS left_on,
    LEAD(stage)      OVER (PARTITION BY partner_id ORDER BY entered_on, id) AS next_stage
FROM stage_events;

CREATE VIEW stage_conversion AS
WITH steps(position, from_stage, to_stage) AS (
    VALUES
        {steps}
),
counts AS (
    SELECT
        s.position,
        s.from_stage,
        s.to_stage,
        (SELECT COUNT(DISTINCT e.partner_id) FROM stage_events e
          WHERE e.stage = s.from_stage) AS entered,
        (SELECT COUNT(DISTINCT a.partner_id) FROM stage_events a
           JOIN stage_events b ON b.partner_id = a.partner_id AND b.stage = s.to_stage
          WHERE a.stage = s.from_stage) AS moved_on,
        (SELECT COUNT(*) FROM stage_spells p
          WHERE p.stage = s.from_stage AND p.left_on IS NULL) AS still_in_stage
    FROM steps s
)
SELECT
    position, from_stage, to_stage, entered, moved_on, still_in_stage,
    CASE WHEN entered > 0 THEN CAST(moved_on AS REAL) / entered END AS conversion
FROM counts;

CREATE VIEW stage_time AS
WITH stages(position, stage) AS (
    VALUES
        {timed_rows}
),
finished AS (
    SELECT stage, julianday(left_on) - julianday(entered_on) AS days
    FROM stage_spells
    WHERE left_on IS NOT NULL
),
ranked AS (
    SELECT
        stage,
        days,
        ROW_NUMBER() OVER (PARTITION BY stage ORDER BY days) AS rn,
        COUNT(*)     OVER (PARTITION BY stage)               AS n
    FROM finished
),
summary AS (
    -- the median is the middle value, or the mean of the two middle values
    SELECT
        stage,
        MAX(n) AS finished_spells,
        AVG(CASE WHEN rn IN ((n + 1) / 2, (n + 2) / 2) THEN days END) AS median_days,
        AVG(days) AS mean_days
    FROM ranked
    GROUP BY stage
)
SELECT
    st.position,
    st.stage,
    COALESCE(su.finished_spells, 0) AS finished_spells,
    (SELECT COUNT(*) FROM stage_spells p
      WHERE p.stage = st.stage AND p.left_on IS NULL) AS still_open,
    su.median_days,
    su.mean_days
FROM stages st
LEFT JOIN summary su ON su.stage = st.stage;

CREATE VIEW response_rate AS
WITH first_out AS (
    SELECT partner_id, MIN(contacted_on) AS first_out_on
    FROM contacts
    WHERE direction = 'out'
    GROUP BY partner_id
),
flagged AS (
    SELECT
        f.partner_id,
        EXISTS (SELECT 1 FROM contacts i
                 WHERE i.partner_id = f.partner_id
                   AND i.direction = 'in'
                   AND i.contacted_on >= f.first_out_on) AS responded
    FROM first_out f
)
SELECT
    COUNT(*) AS contacted_partners,
    COALESCE(SUM(responded), 0) AS responded_partners,
    CASE WHEN COUNT(*) > 0 THEN CAST(SUM(responded) AS REAL) / COUNT(*) END AS response_rate
FROM flagged;
"""


VIEWS = views_sql()


def create_views(conn: sqlite3.Connection, line: tuple[str, ...] = MAIN_LINE,
                 timed: tuple[str, ...] = TIMED_STAGES) -> None:
    """(Re)create the metric views; they hold no data, so this is always safe."""
    conn.executescript(views_sql(line, timed))


def conversion(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT from_stage, to_stage, entered, moved_on, still_in_stage, conversion"
        " FROM stage_conversion ORDER BY position"
    ).fetchall()
    return [dict(r) for r in rows]


def time_in_stage(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT stage, finished_spells, still_open, median_days, mean_days"
        " FROM stage_time ORDER BY position"
    ).fetchall()
    return [dict(r) for r in rows]


def response(conn: sqlite3.Connection) -> dict:
    return dict(conn.execute(
        "SELECT contacted_partners, responded_partners, response_rate FROM response_rate"
    ).fetchone())


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def _days(x: float | None) -> str:
    return "-" if x is None else f"{x:g}"


def report(conn: sqlite3.Connection, unit: str = "partners", with_response: bool = True) -> str:
    """The views as plain text tables. `unit` names what moves through the stages."""
    lines = [f"Stage conversion (naive snapshot: {unit} still in the stage count as not converted)"]
    lines.append(f"  {'step':<26} {'entered':>7} {'moved on':>8} {'still in':>8} {'conversion':>10}")
    for r in conversion(conn):
        step = f"{r['from_stage']} -> {r['to_stage']}"
        lines.append(f"  {step:<26} {r['entered']:>7} {r['moved_on']:>8} {r['still_in_stage']:>8} "
                     f"{_pct(r['conversion']):>10}")
    lines.append("")
    lines.append("Time in stage, calendar days (naive: finished stays only, open stays left out)")
    lines.append(f"  {'stage':<12} {'finished':>8} {'open':>5} {'median':>7} {'mean':>7}")
    for r in time_in_stage(conn):
        mean = "-" if r["mean_days"] is None else f"{r['mean_days']:.1f}"
        lines.append(f"  {r['stage']:<12} {r['finished_spells']:>8} {r['still_open']:>5} "
                     f"{_days(r['median_days']):>7} {mean:>7}")
    if not with_response:
        return "\n".join(lines)
    lines.append("")
    rr = response(conn)
    lines.append(f"Response rate: {rr['responded_partners']} of {rr['contacted_partners']} partners "
                 f"written to replied ({_pct(rr['response_rate'])})")
    return "\n".join(lines)
