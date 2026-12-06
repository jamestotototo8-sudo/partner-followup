"""HTTP API. The interactive OpenAPI page at /docs is the user interface.

Run it with `partner-followup serve --db demo.db` and open
http://127.0.0.1:8000/docs.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

from enum import Enum

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import __version__
from .censoring import DEFAULT_WINDOW_DAYS
from .compare import side_by_side
from .db import connect
from .export import to_csv
from .fit_score import load_rule, score
from .followups import load_config, queue
from .importer import (CHANNELS, DIRECTIONS, SQLITE_MAX_INT, RowError, clean_audience,
                       clean_channel, clean_date, clean_direction, clean_domain, clean_flag, clean_tags, clean_text,
                       find_partner, insert_contact, insert_partner)
from .pipeline import STAGES, IllegalTransition, current_stage, history, move
from .segments import BadFilter, Segment, normalise
from .tasks import TaskRefused, record, task_history
from . import workbook

DESCRIPTION = """
A CRM-lite for partnership outreach. Partners carry tags and a fit score whose
every point is explained; stage moves follow written rules and are kept as
history; the follow-up queue says who to contact today and why. A queue item can
be marked done or snoozed to a later date, and those actions are kept as history too.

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


# POST /partners/10/followup/snooze on the seeded demo data.
TASK_EXAMPLE = {
    "id": 1, "partner_id": 10, "action": "snoozed", "acted_on": "2026-12-04", "due_on": "2026-11-18",
    "snooze_until": "2026-12-12", "back_on": "2026-12-14", "note": "their board meets on 10 December"}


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
    snoozed_until: date | None = Field(default=None, description="Set when the item is back from a snooze; "
                                                                 "due_on is then the day it came back.")


class FollowUpQueue(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "as_of": "2026-12-04", "count": 8, "items": [{
            "partner_id": 10, "name": "Kestrel Launch Lab", "stage": "contacted",
            "stage_since": "2026-11-04", "fit_score": 50, "fit_lines": KESTREL_FIT_LINES,
            "last_contact": "2026-11-11", "days_since_last_contact": 23, "due_on": "2026-11-18",
            "business_days_overdue": 11,
            "reason": "no reply yet; send a follow-up: last contact 2026-11-11 (out, linkedin), "
                      "wait is 5 business days", "snoozed_until": None}]}]})

    as_of: date
    count: int
    items: list[FollowUpItem]


class NaiveStep(BaseModel):
    entered: int = Field(description="Partners who ever entered the first stage.")
    moved_on: int = Field(description="Of those, partners who ever entered the second stage.")
    still_in_stage: int = Field(description="Partners whose latest stage is the first one; "
                                            "the naive rate counts them as not converted.")
    conversion: float | None = Field(description="moved_on / entered; null if nobody entered.")


class MaturedStep(BaseModel):
    matured: int = Field(description="Partners who first entered the first stage at least "
                                     "window_days before as_of.")
    converted_in_window: int = Field(description="Of those, partners who entered the second "
                                                 "stage within window_days.")
    conversion: float | None = Field(description="converted_in_window / matured; null if none matured.")


class StepMetrics(BaseModel):
    from_stage: str
    to_stage: str
    naive: NaiveStep
    censoring_aware: MaturedStep


class NaiveTime(BaseModel):
    finished_stays: int
    open_stays: int = Field(description="Stays still in progress, left out of the naive median.")
    median_days: float | None
    mean_days: float | None


class KaplanMeierTime(BaseModel):
    stays: int = Field(description="Every stay entered by as_of, finished or not.")
    censored: int = Field(description="Stays still open on as_of: counted as 'at least this long'.")
    km_median_days: float | None = Field(description="Kaplan-Meier median; null if there are no "
                                                     "stays or survival never falls to one half.")


class StageTimeMetrics(BaseModel):
    stage: str
    naive: NaiveTime
    censoring_aware: KaplanMeierTime


class ResponseRate(BaseModel):
    contacted_partners: int
    responded_partners: int
    response_rate: float | None


class PipelineMetrics(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "as_of": "2026-12-04", "window_days": 30,
        "conversion": [{
            "from_stage": "contacted", "to_stage": "responded",
            "naive": {"entered": 9, "moved_on": 5, "still_in_stage": 3, "conversion": 5 / 9},
            "censoring_aware": {"matured": 6, "converted_in_window": 4, "conversion": 4 / 6}}],
        "time_in_stage": [{
            "stage": "contacted",
            "naive": {"finished_stays": 6, "open_stays": 3, "median_days": 6.0, "mean_days": 9.5},
            "censoring_aware": {"stays": 9, "censored": 3, "km_median_days": 11.0}}],
        "response_rate": {"contacted_partners": 9, "responded_partners": 6, "response_rate": 6 / 9}}]})

    as_of: date | None = Field(description="Date the censoring-aware figures are worked out for; "
                                            "null only when there is no stage history.")
    window_days: int
    conversion: list[StepMetrics]
    time_in_stage: list[StageTimeMetrics]
    response_rate: ResponseRate


class Problem(BaseModel):
    detail: str


# Request bodies for adding records. Each check calls the same function the
# CSV importer uses, so the API accepts and refuses exactly what a sheet row
# would, with the same message. Unknown fields are refused too, so a typo
# such as "warmintro" is reported instead of silently ignored.

def _date_or_text(value, column: str):
    return clean_date(value, column) if isinstance(value, str) else value


class NewPartner(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "name": "Juniper Robotics Club", "domain": "juniper-robotics.example",
        "category": "university_club", "region": "Boston", "audience_size": 450,
        "has_partner_program": False, "warm_intro": True, "owner": "kb",
        "created_on": "2026-12-04", "tags": ["students"]}]})

    name: str
    domain: str = Field(description="Web domain such as name.example; one partner per domain.")
    category: str = Field(description="For example accelerator, university_club, coworking, "
                                      "developer_community, media; anything else scores as other.")
    region: str | None = None
    audience_size: int | None = Field(default=None, description="Whole number of 0 or more; null if unknown.")
    has_partner_program: bool = False
    warm_intro: bool = False
    owner: str | None = None
    created_on: date = Field(default_factory=date.today, description="Defaults to today.")
    tags: list[str] = []

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_text(v, "name")

    @field_validator("category")
    @classmethod
    def _category(cls, v: str) -> str:
        return clean_text(v, "category").lower()

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str) -> str:
        return clean_domain(v)

    @field_validator("region", "owner")
    @classmethod
    def _optional_text(cls, v: str | None) -> str | None:
        return (v or "").strip() or None

    @field_validator("audience_size", mode="before")
    @classmethod
    def _audience(cls, v):
        return clean_audience(v)

    @field_validator("has_partner_program", "warm_intro", mode="before")
    @classmethod
    def _flags(cls, v, info):
        return bool(clean_flag(v, info.field_name)) if isinstance(v, str) else v

    @field_validator("created_on", mode="before")
    @classmethod
    def _created(cls, v):
        return _date_or_text(v, "created_on")

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return _check_tags(v)


def _check_tags(values: list[str]) -> list[str]:
    for tag in values:
        if ";" in tag:
            raise RowError(f"tag '{tag}' contains ';', which separates tags in the CSV format")
    return clean_tags(values)


class NewTags(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"tags": ["Fintech"]}]})

    tags: list[str] = Field(min_length=1, description="Tags to add; stored in lower case. "
                                                      "A tag the partner already has is left as it is.")

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        cleaned = _check_tags(v)
        if not cleaned:
            raise ValueError("give at least one tag that is not blank")
        return cleaned


class NewContact(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "contacted_on": "2026-12-04", "channel": "email", "direction": "in",
        "summary": "replied; asked for a call next week"}]})

    contacted_on: date
    channel: str = Field(json_schema_extra={"enum": list(CHANNELS)})
    direction: str = Field(json_schema_extra={"enum": list(DIRECTIONS)},
                           description="out: we contacted them; in: they contacted us.")
    summary: str = ""

    @field_validator("contacted_on", mode="before")
    @classmethod
    def _contacted(cls, v):
        return _date_or_text(v, "contacted_on")

    @field_validator("channel")
    @classmethod
    def _channel(cls, v: str) -> str:
        return clean_channel(v)

    @field_validator("direction")
    @classmethod
    def _direction(cls, v: str) -> str:
        return clean_direction(v)

    @field_validator("summary")
    @classmethod
    def _summary(cls, v: str) -> str:
        return v.strip()


class LoggedContact(Contact):
    partner_id: int


class MarkDone(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "on": "2026-12-04", "note": "sent the case study by email"}]})

    on: date = Field(description="Day the follow-up was dealt with; the partner must be in the queue that day.")
    note: str = ""

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        return v.strip()


class Snooze(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "on": "2026-12-04", "until": "2026-12-12", "note": "their board meets on 10 December"}]})

    on: date = Field(description="Day the item is snoozed; the partner must be in the queue that day.")
    until: date = Field(description="Day to bring it back; a weekend or holiday moves it to the next business day.")
    note: str = Field(description="Why it can wait; required.")

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a snooze needs a note saying why")
        return v.strip()

    @model_validator(mode="after")
    def _later(self):
        if self.until <= self.on:
            raise ValueError(f"until {self.until} must be after on {self.on}")
        return self


class TaskAction(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [TASK_EXAMPLE]})

    id: int
    partner_id: int
    action: str = Field(description="done or snoozed.")
    acted_on: date
    due_on: date = Field(description="Due date of the queue item when the action was taken.")
    snooze_until: date | None
    back_on: date | None = Field(description="First business day on or after snooze_until: "
                                             "the day the item returns to the queue.")
    note: str


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ExportFile(str, Enum):
    partners = "partners.csv"
    stages = "stages.csv"
    contacts = "contacts.csv"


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
        # An id SQLite cannot hold cannot be on file; asking would raise OverflowError.
        row = None if abs(partner_id) > SQLITE_MAX_INT else conn.execute(
            "SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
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

    def segment_or_422(**kwargs) -> Segment:
        try:
            return Segment.build(**kwargs)
        except BadFilter as e:
            raise HTTPException(422, str(e)) from None

    bad_filter = {422: {"model": Problem, "description": "A filter value is blank, negative or not a stage"}}

    @app.get("/partners", summary="List partners with stage and fit score, optionally one segment",
             responses=bad_filter)
    def list_partners(
        tag: list[str] = Query(default=[], examples=[["fintech"]],
                               description="Keep partners carrying this tag; repeat it to require "
                                           "several tags at once. Upper or lower case does not matter."),
        stage: str | None = Query(default=None, examples=["contacted"],
                                  description=f"Keep partners whose current stage is this one: {', '.join(STAGES)}."),
        min_fit: int | None = Query(default=None, examples=[50],
                                    description="Keep partners whose fit score is at least this."),
        owner: str | None = Query(default=None, examples=["kb"],
                                  description="Keep partners with this owner. Upper or lower case does not matter."),
        conn: sqlite3.Connection = Depends(get_conn),
    ) -> list[PartnerSummary]:
        """With no query parameters every partner is listed. Each parameter given narrows
        the list, and a partner must meet all of them."""
        segment = segment_or_422(tags=tag, stage=stage, min_fit=min_fit, owner=owner)
        out = []
        for (pid,) in conn.execute("SELECT id FROM partners ORDER BY name").fetchall():
            rec = partner_or_404(conn, pid)
            item = {"id": pid, "name": rec["name"], "category": rec["category"],
                    "tags": rec["tags"], "stage": current_stage(conn, pid),
                    "fit_score": score(rec, rule).total}
            if segment.matches(tags=item["tags"], stage=item["stage"], fit_score=item["fit_score"],
                               owner=rec["owner"]):
                out.append(item)
        return out

    @app.post("/partners", status_code=201, summary="Add a partner",
              responses={409: {"model": Problem, "description": "A partner with this domain already exists"}})
    def add_partner(body: NewPartner, conn: sqlite3.Connection = Depends(get_conn)) -> PartnerDetail:
        """Checks are the same as for a row of partners.csv. The new partner has no stage
        yet; record its first stage with POST /partners/{partner_id}/stage."""
        existing = find_partner(conn, body.domain)
        if existing is not None:
            raise HTTPException(409, f"a partner with domain '{body.domain}' already exists: "
                                     f"id {existing['id']}, {existing['name']}")
        rec = {
            "partner_key": body.domain, "name": body.name, "domain": body.domain,
            "category": body.category, "region": body.region, "audience_size": body.audience_size,
            "has_partner_program": int(body.has_partner_program), "warm_intro": int(body.warm_intro),
            "owner": body.owner, "created_on": body.created_on.isoformat(),
        }
        try:
            pid = insert_partner(conn, rec, body.tags)
        except sqlite3.IntegrityError:  # another request added the same domain in between
            raise HTTPException(409, f"a partner with domain '{body.domain}' already exists") from None
        conn.commit()
        return detail(conn, pid)

    @app.post("/partners/{partner_id}/contacts", status_code=201, summary="Log a contact with a partner",
              responses={**not_found,
                         409: {"model": Problem, "description": "The same contact is already logged"}})
    def log_contact(partner_id: int, body: NewContact,
                    conn: sqlite3.Connection = Depends(get_conn)) -> LoggedContact:
        """Checks are the same as for a row of contacts.csv. Logging a contact restarts the
        follow-up clock; a reply (direction in) while the partner is still 'contacted' puts it
        in the queue at once as a reminder to record the response."""
        partner_or_404(conn, partner_id)
        on = body.contacted_on.isoformat()
        cid = insert_contact(conn, partner_id, on, body.channel, body.direction, body.summary)
        if cid is None:
            raise HTTPException(409, f"this contact is already logged for partner {partner_id} "
                                     f"({on}, {body.channel}, {body.direction})")
        conn.commit()
        return LoggedContact(id=cid, partner_id=partner_id, contacted_on=body.contacted_on,
                             channel=body.channel, direction=body.direction, summary=body.summary)

    @app.post("/partners/{partner_id}/tags", summary="Add tags to a partner", responses=not_found)
    def add_tags(partner_id: int, body: NewTags, conn: sqlite3.Connection = Depends(get_conn)) -> PartnerDetail:
        """Returns the partner with its new tag list and fit score, since scoring tags
        (fintech, students, founders, b2b) change the score."""
        partner_or_404(conn, partner_id)
        conn.executemany("INSERT OR IGNORE INTO partner_tags (partner_id, tag) VALUES (?, ?)",
                         [(partner_id, t) for t in body.tags])
        conn.commit()
        return detail(conn, partner_id)

    @app.delete("/partners/{partner_id}/tags/{tag}", summary="Remove a tag from a partner",
                responses={404: {"model": Problem, "description": "No partner with this id, or it lacks the tag"}})
    def remove_tag(partner_id: int, tag: str, conn: sqlite3.Connection = Depends(get_conn)) -> PartnerDetail:
        """Upper or lower case does not matter: removing `FinTech` removes `fintech`."""
        rec = partner_or_404(conn, partner_id)
        wanted = normalise(tag)
        stored = [t for t in rec["tags"] if normalise(t) == wanted]
        if not stored:
            raise HTTPException(404, f"partner {partner_id} has no tag '{wanted}'; "
                                     f"its tags are: {', '.join(rec['tags']) or 'none'}")
        conn.executemany("DELETE FROM partner_tags WHERE partner_id = ? AND tag = ?",
                         [(partner_id, t) for t in stored])
        conn.commit()
        return detail(conn, partner_id)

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

    task_responses = {**not_found,
                      409: {"model": Problem, "description": "The partner is not in the queue that day, "
                                                             "or the date is before its last action"}}

    def act(conn, partner_id: int, action: str, on: date, until: date | None, note: str) -> dict:
        partner_or_404(conn, partner_id)
        try:
            out = record(conn, partner_id, action, on, until, note, rule, config)
        except TaskRefused as e:
            raise HTTPException(409, str(e)) from None
        conn.commit()
        return out

    @app.post("/partners/{partner_id}/followup/done", status_code=201, responses=task_responses,
              summary="Mark a partner's follow-up done")
    def mark_done(partner_id: int, body: MarkDone, conn: sqlite3.Connection = Depends(get_conn)) -> TaskAction:
        """The item leaves the queue and stays out until the next contact or stage move is
        recorded; the queue then works out the next due date from that."""
        return act(conn, partner_id, "done", body.on, None, body.note)

    @app.post("/partners/{partner_id}/followup/snooze", status_code=201, responses=task_responses,
              summary="Snooze a partner's follow-up to a later date")
    def snooze(partner_id: int, body: Snooze, conn: sqlite3.Connection = Depends(get_conn)) -> TaskAction:
        """The item leaves the queue until `until` (the next business day if that is a weekend
        or holiday) and comes back due that day. A contact or stage move before then ends the
        snooze, because the item it was set on has changed."""
        return act(conn, partner_id, "snoozed", body.on, body.until, body.note)

    @app.get("/partners/{partner_id}/followup/history", responses=not_found,
             summary="Every done and snooze action for a partner, oldest first")
    def followup_history(partner_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> list[TaskAction]:
        partner_or_404(conn, partner_id)
        return task_history(conn, partner_id, config)

    @app.get("/followups", summary="Who is due for a follow-up, and why", responses=bad_filter)
    def followups(
        as_of: date = Query(default_factory=date.today, examples=["2026-12-04"],
                            description="Day to build the queue for (YYYY-MM-DD). Defaults to today."),
        owner: str | None = Query(default=None, examples=["kb"],
                                  description="Only this owner's partners. Upper or lower case does not matter."),
        min_fit: int | None = Query(default=None, examples=[50],
                                    description="Only partners whose fit score is at least this."),
        conn: sqlite3.Connection = Depends(get_conn),
    ) -> FollowUpQueue:
        """Filters only remove items; the order and the due dates of the rest are unchanged,
        and `count` is the number of items left."""
        segment = segment_or_422(owner=owner, min_fit=min_fit)
        owners = dict(conn.execute("SELECT id, owner FROM partners").fetchall())
        items = [i for i in queue(conn, as_of, rule, config)
                 if segment.matches(tags=(), stage=i.stage, fit_score=i.fit_score, owner=owners[i.partner_id])]
        return {"as_of": as_of.isoformat(), "count": len(items), "items": [i.as_dict() for i in items]}

    @app.get("/metrics", summary="Pipeline metrics, naive and censoring-aware side by side")
    def metrics(
        as_of: date | None = Query(default=None, examples=["2026-12-04"],
                                   description="Day the censoring-aware figures are worked out for "
                                               "(YYYY-MM-DD). Defaults to the last date in the stage history."),
        window: int = Query(default=DEFAULT_WINDOW_DAYS, ge=1, le=3650, examples=[30],
                            description="Days a partner must have been in a stage to count in the "
                                        "matured cohort, and days it has to move on."),
        conn: sqlite3.Connection = Depends(get_conn),
    ) -> PipelineMetrics:
        """The naive figures count everything in the database and treat partners still in
        a stage as finished: still in the first stage means not converted, and open stays
        are left out of time in stage. The censoring-aware figures look only at what was
        known on `as_of`: conversion over partners who entered at least `window` days
        earlier, and a Kaplan-Meier median that counts open stays as "at least this long".
        On the invented demo data these numbers are illustrative only."""
        return side_by_side(conn, as_of, window)

    @app.get("/export/weekly.xlsx", summary="Download the weekly Excel workbook",
             response_class=Response,
             responses={200: {"content": {XLSX: {}},
                              "description": "Two sheets: Follow-ups and Pipeline metrics"}})
    def export_weekly(
        as_of: date = Query(default_factory=date.today, examples=["2026-12-04"],
                            description="Report date (YYYY-MM-DD) for the queue and the metrics. "
                                        "Defaults to today."),
        window: int = Query(default=DEFAULT_WINDOW_DAYS, ge=1, le=3650, examples=[30],
                            description="Matured-cohort window in days, as on GET /metrics."),
        conn: sqlite3.Connection = Depends(get_conn),
    ) -> Response:
        """Sheet `Follow-ups` holds the queue GET /followups returns for `as_of`, with each
        partner's owner; sheet `Pipeline metrics` holds the figures GET /metrics returns for
        the same date, naive and censoring-aware in neighbouring columns. On the invented
        demo data the second row of each sheet says the figures are illustrative only."""
        wb = workbook.build(conn, as_of, window, rule, config)
        name = f"weekly-{as_of.isoformat()}.xlsx"
        return Response(workbook.to_bytes(wb), media_type=XLSX,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/export/{file}", summary="Download partners, stage history or contacts as CSV",
             response_class=Response,
             responses={200: {"content": {"text/csv": {"example":
                 "domain,contacted_on,channel,direction,summary\n"
                 "harborview-founders.example,2026-10-08,email,out,intro through a mutual contact\n"}},
                 "description": "CSV in the import format"}})
    def export_csv(file: ExportFile, conn: sqlite3.Connection = Depends(get_conn)) -> Response:
        """The same columns the importer reads, so the file can be opened in Google Sheets,
        edited and imported again. A cell starting with = + - @ (or a tab or carriage
        return) is written with a single quote in front, so a spreadsheet shows it as text
        instead of running it as a formula; the importer removes that quote again."""
        text, _ = to_csv(conn, file.name)
        return Response(text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{file.value}"'})

    return app
