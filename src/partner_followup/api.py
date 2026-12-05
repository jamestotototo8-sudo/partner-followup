"""HTTP API. The interactive OpenAPI page at /docs is the user interface.

Run it with `partner-followup serve --db demo.db` and open
http://127.0.0.1:8000/docs.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .db import connect
from .fit_score import load_rule, score
from .followups import load_config, queue
from .pipeline import IllegalTransition, current_stage, history, move

DESCRIPTION = """
A CRM-lite for partnership outreach. Partners carry tags and a fit score whose
every point is explained; stage moves follow written rules and are kept as
history; the follow-up queue says who to contact today and why.

**This app never sends email.** The queue is a to-do list for a person.
The demo database holds invented partners only.
"""


# Response and request models. They exist so the /docs page shows the real
# field names, and the examples are taken from the invented demo data
# (python -m partner_followup seed, GET calls on 2026-12-04).

KESTREL_FIT_LINES = [
    {"criterion": "category", "points": 25, "reason": "category is accelerator"},
    {"criterion": "audience", "points": 5, "reason": "audience 700 is at least 200"},
    {"criterion": "warm_intro", "points": 15, "reason": "warm introduction available"},
    {"criterion": "partner_program", "points": 0, "reason": "no partner programme"},
    {"criterion": "region", "points": 0, "reason": "region 'Denver' is not a target region"},
    {"criterion": "tags", "points": 5, "reason": "tags founders (+5)"},
]
KESTREL_HISTORY = [
    {"stage": "identified", "entered_on": "2026-11-02", "reason": None},
    {"stage": "researched", "entered_on": "2026-11-03", "reason": None},
    {"stage": "contacted", "entered_on": "2026-11-04", "reason": None},
]


class FitLine(BaseModel):
    criterion: str = Field(description="One criterion of the rule in fit_score.toml.")
    points: int
    reason: str


class FitBreakdown(BaseModel):
    total: int = Field(description="Sum of the points on the lines.")
    max_total: int = Field(description="Best possible score under the current rule.")
    lines: list[FitLine]


class StageEvent(BaseModel):
    stage: str
    entered_on: date
    reason: str | None = Field(description="Written reason; present for lost and parked.")


class Contact(BaseModel):
    id: int
    contacted_on: date
    channel: str
    direction: str = Field(description="out: we contacted them; in: they contacted us.")
    summary: str


class PartnerSummary(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 10, "name": "Kestrel Launch Lab", "category": "accelerator",
        "tags": ["founders"], "stage": "contacted", "fit_score": 50}]})

    id: int
    name: str
    category: str
    tags: list[str]
    stage: str | None = Field(description="Current stage; null if no stage has been recorded yet.")
    fit_score: int


class PartnerDetail(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 10, "name": "Kestrel Launch Lab", "domain": "kestrel-launch.example",
        "category": "accelerator", "region": "Denver", "audience_size": 700,
        "has_partner_program": False, "warm_intro": True, "owner": "kb",
        "created_on": "2026-11-02", "tags": ["founders"],
        "fit": {"total": 50, "max_total": 100, "lines": KESTREL_FIT_LINES},
        "stage": "contacted", "history": KESTREL_HISTORY,
        "contacts": [
            {"id": 22, "contacted_on": "2026-11-04", "channel": "email", "direction": "out",
             "summary": "first outreach"},
            {"id": 23, "contacted_on": "2026-11-11", "channel": "linkedin", "direction": "out",
             "summary": "follow-up 1"},
        ]}]})

    id: int
    name: str
    domain: str
    category: str
    region: str | None
    audience_size: int | None = Field(description="null means unknown.")
    has_partner_program: bool
    warm_intro: bool
    owner: str | None
    created_on: date
    tags: list[str]
    fit: FitBreakdown
    stage: str | None
    history: list[StageEvent]
    contacts: list[Contact]


class StageMove(BaseModel):
    stage: str = Field(examples=["researched"])
    on: date = Field(examples=["2026-12-04"])
    reason: str | None = Field(default=None, examples=[None],
                               description="Required when moving to lost or parked.")


class StageMoveResult(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 11, "stage": "researched", "history": [
            {"stage": "identified", "entered_on": "2026-11-09", "reason": None},
            {"stage": "researched", "entered_on": "2026-12-04", "reason": None}]}]})

    id: int
    stage: str | None
    history: list[StageEvent]


class FollowUpItem(BaseModel):
    partner_id: int
    name: str
    stage: str
    stage_since: date
    fit_score: int
    fit_lines: list[FitLine]
    last_contact: date | None
    days_since_last_contact: int | None = Field(description="Calendar days, weekends included.")
    due_on: date
    business_days_overdue: int = Field(description="Business days after due_on up to as_of; "
                                                   "weekends and holidays not counted.")
    reason: str


class FollowUpQueue(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "as_of": "2026-12-04", "count": 8, "items": [{
            "partner_id": 10, "name": "Kestrel Launch Lab", "stage": "contacted",
            "stage_since": "2026-11-04", "fit_score": 50, "fit_lines": KESTREL_FIT_LINES,
            "last_contact": "2026-11-11", "days_since_last_contact": 23, "due_on": "2026-11-18",
            "business_days_overdue": 11,
            "reason": "no reply yet; send a follow-up: last contact 2026-11-11 (out, linkedin), "
                      "wait is 5 business days"}]}]})

    as_of: date
    count: int
    items: list[FollowUpItem]


class Problem(BaseModel):
    detail: str


def create_app(db_path: str | Path, followups_config: str | Path | None = None) -> FastAPI:
    app = FastAPI(title="partner-followup", version=__version__, description=DESCRIPTION)
    rule = load_rule()
    config = load_config(followups_config)

    def get_conn() -> Iterator[sqlite3.Connection]:
        conn = connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    def partner_or_404(conn, partner_id: int) -> dict:
        row = conn.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"no partner with id {partner_id}")
        rec = dict(row)
        rec["tags"] = [r["tag"] for r in conn.execute(
            "SELECT tag FROM partner_tags WHERE partner_id = ? ORDER BY tag", (partner_id,))]
        return rec

    def detail(conn, partner_id: int) -> dict:
        rec = partner_or_404(conn, partner_id)
        contacts = [dict(r) for r in conn.execute(
            "SELECT id, contacted_on, channel, direction, summary FROM contacts"
            " WHERE partner_id = ? ORDER BY contacted_on, id", (partner_id,))]
        return {**rec, "fit": score(rec, rule).as_dict(), "stage": current_stage(conn, partner_id),
                "history": history(conn, partner_id), "contacts": contacts}

    not_found = {404: {"model": Problem, "description": "No partner with this id"}}

    @app.get("/partners", summary="List partners with stage and fit score")
    def list_partners(conn: sqlite3.Connection = Depends(get_conn)) -> list[PartnerSummary]:
        out = []
        for (pid,) in conn.execute("SELECT id FROM partners ORDER BY name").fetchall():
            rec = partner_or_404(conn, pid)
            out.append({"id": pid, "name": rec["name"], "category": rec["category"],
                        "tags": rec["tags"], "stage": current_stage(conn, pid),
                        "fit_score": score(rec, rule).total})
        return out

    @app.get("/partners/{partner_id}", summary="One partner: record, fit breakdown, stage history, contacts",
             responses=not_found)
    def get_partner(partner_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> PartnerDetail:
        return detail(conn, partner_id)

    @app.post("/partners/{partner_id}/stage", summary="Move a partner to a new stage",
              responses={**not_found,
                         409: {"model": Problem, "description": "The move breaks a pipeline rule"}})
    def move_stage(partner_id: int, body: StageMove,
                   conn: sqlite3.Connection = Depends(get_conn)) -> StageMoveResult:
        partner_or_404(conn, partner_id)
        try:
            move(conn, partner_id, body.stage, body.on.isoformat(), body.reason)
        except IllegalTransition as e:
            raise HTTPException(409, str(e)) from None
        conn.commit()
        return {"id": partner_id, "stage": current_stage(conn, partner_id), "history": history(conn, partner_id)}

    @app.get("/followups", summary="Who is due for a follow-up, and why")
    def followups(
        as_of: date = Query(default_factory=date.today, examples=["2026-12-04"],
                            description="Day to build the queue for (YYYY-MM-DD). Defaults to today."),
        conn: sqlite3.Connection = Depends(get_conn),
    ) -> FollowUpQueue:
        items = queue(conn, as_of, rule, config)
        return {"as_of": as_of.isoformat(), "count": len(items), "items": [i.as_dict() for i in items]}

    return app
