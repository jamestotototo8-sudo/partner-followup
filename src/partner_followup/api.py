"""HTTP API. The interactive OpenAPI page at /docs is the user interface.

Run it with `partner-followup serve --db demo.db` and open
http://127.0.0.1:8000/docs.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Query, Response

from . import __version__
from .api_models import (ExportFile, FollowUpQueue, LoggedContact, MarkDone, NewContact, NewPartner,
                         NewTags, PartnerDetail, PartnerSummary, PipelineMetrics, Problem, Snooze,
                         StageMove, StageMoveResult, TaskAction)
from .censoring import DEFAULT_WINDOW_DAYS
from .compare import side_by_side
from .db import connect
from .export import to_csv
from .fit_score import load_rule, score
from .followups import load_config, queue
from .importer import SQLITE_MAX_INT, find_partner, insert_contact, insert_partner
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

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Error answers listed on the /docs page, shared by the routes that can give them.
NOT_FOUND = {404: {"model": Problem, "description": "No partner with this id"}}
BAD_FILTER = {422: {"model": Problem, "description": "A filter value is blank, negative or not a stage"}}
TASK_REFUSED = {**NOT_FOUND,
                409: {"model": Problem, "description": "The partner is not in the queue that day, "
                                                       "or the date is before its last action"}}


def load_partner(conn: sqlite3.Connection, partner_id: int) -> dict | None:
    """The partner's row with its tags in alphabetical order, or None if there is none.

    An id SQLite cannot hold cannot be on file, and asking for it would raise
    OverflowError, so it is answered as missing without a query.
    """
    if abs(partner_id) > SQLITE_MAX_INT:
        return None
    row = conn.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
    if row is None:
        return None
    rec = dict(row)
    rec["tags"] = [r["tag"] for r in conn.execute(
        "SELECT tag FROM partner_tags WHERE partner_id = ? ORDER BY tag", (partner_id,))]
    return rec


def partner_record(body: NewPartner) -> dict:
    """A checked POST /partners body as the row insert_partner stores; the domain is the key."""
    return {
        "partner_key": body.domain, "name": body.name, "domain": body.domain,
        "category": body.category, "region": body.region, "audience_size": body.audience_size,
        "has_partner_program": int(body.has_partner_program), "warm_intro": int(body.warm_intro),
        "owner": body.owner, "created_on": body.created_on.isoformat(),
    }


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
        rec = load_partner(conn, partner_id)
        if rec is None:
            raise HTTPException(404, f"no partner with id {partner_id}")
        return rec

    def detail(conn, partner_id: int) -> dict:
        rec = partner_or_404(conn, partner_id)
        contacts = [dict(r) for r in conn.execute(
            "SELECT id, contacted_on, channel, direction, summary FROM contacts"
            " WHERE partner_id = ? ORDER BY contacted_on, id", (partner_id,))]
        return {**rec, "fit": score(rec, rule).as_dict(), "stage": current_stage(conn, partner_id),
                "history": history(conn, partner_id), "contacts": contacts}

    def segment_or_422(**kwargs) -> Segment:
        try:
            return Segment.build(**kwargs)
        except BadFilter as e:
            raise HTTPException(422, str(e)) from None

    @app.get("/partners", summary="List partners with stage and fit score, optionally one segment",
             responses=BAD_FILTER)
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
            rec = load_partner(conn, pid)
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
        try:
            pid = insert_partner(conn, partner_record(body), body.tags)
        except sqlite3.IntegrityError:  # another request added the same domain in between
            raise HTTPException(409, f"a partner with domain '{body.domain}' already exists") from None
        conn.commit()
        return detail(conn, pid)

    @app.post("/partners/{partner_id}/contacts", status_code=201, summary="Log a contact with a partner",
              responses={**NOT_FOUND,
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

    @app.post("/partners/{partner_id}/tags", summary="Add tags to a partner", responses=NOT_FOUND)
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
             responses=NOT_FOUND)
    def get_partner(partner_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> PartnerDetail:
        return detail(conn, partner_id)

    @app.post("/partners/{partner_id}/stage", summary="Move a partner to a new stage",
              responses={**NOT_FOUND,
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

    def act(conn, partner_id: int, action: str, on: date, until: date | None, note: str) -> dict:
        partner_or_404(conn, partner_id)
        try:
            out = record(conn, partner_id, action, on, until, note, rule, config)
        except TaskRefused as e:
            raise HTTPException(409, str(e)) from None
        conn.commit()
        return out

    @app.post("/partners/{partner_id}/followup/done", status_code=201, responses=TASK_REFUSED,
              summary="Mark a partner's follow-up done")
    def mark_done(partner_id: int, body: MarkDone, conn: sqlite3.Connection = Depends(get_conn)) -> TaskAction:
        """The item leaves the queue and stays out until the next contact or stage move is
        recorded; the queue then works out the next due date from that."""
        return act(conn, partner_id, "done", body.on, None, body.note)

    @app.post("/partners/{partner_id}/followup/snooze", status_code=201, responses=TASK_REFUSED,
              summary="Snooze a partner's follow-up to a later date")
    def snooze(partner_id: int, body: Snooze, conn: sqlite3.Connection = Depends(get_conn)) -> TaskAction:
        """The item leaves the queue until `until` (the next business day if that is a weekend
        or holiday) and comes back due that day. A contact or stage move before then ends the
        snooze, because the item it was set on has changed."""
        return act(conn, partner_id, "snoozed", body.on, body.until, body.note)

    @app.get("/partners/{partner_id}/followup/history", responses=NOT_FOUND,
             summary="Every done and snooze action for a partner, oldest first")
    def followup_history(partner_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> list[TaskAction]:
        partner_or_404(conn, partner_id)
        return task_history(conn, partner_id, config)

    @app.get("/followups", summary="Who is due for a follow-up, and why", responses=BAD_FILTER)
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
