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
from pydantic import BaseModel, Field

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


class StageMove(BaseModel):
    stage: str = Field(examples=["researched"])
    on: date = Field(examples=["2026-12-04"])
    reason: str | None = Field(default=None, examples=[None],
                               description="Required when moving to lost or parked.")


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

    @app.get("/partners", summary="List partners with stage and fit score")
    def list_partners(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict]:
        out = []
        for (pid,) in conn.execute("SELECT id FROM partners ORDER BY name").fetchall():
            rec = partner_or_404(conn, pid)
            out.append({"id": pid, "name": rec["name"], "category": rec["category"],
                        "tags": rec["tags"], "stage": current_stage(conn, pid),
                        "fit_score": score(rec, rule).total})
        return out

    @app.get("/partners/{partner_id}", summary="One partner: record, fit breakdown, stage history, contacts")
    def get_partner(partner_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        rec = partner_or_404(conn, partner_id)
        contacts = [dict(r) for r in conn.execute(
            "SELECT contacted_on, channel, direction, summary FROM contacts"
            " WHERE partner_id = ? ORDER BY contacted_on, id", (partner_id,))]
        return {**rec, "fit": score(rec, rule).as_dict(), "stage": current_stage(conn, partner_id),
                "history": history(conn, partner_id), "contacts": contacts}

    @app.post("/partners/{partner_id}/stage", summary="Move a partner to a new stage",
              responses={409: {"description": "The move breaks a pipeline rule"}})
    def move_stage(partner_id: int, body: StageMove, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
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
    ) -> dict:
        items = queue(conn, as_of, rule, config)
        return {"as_of": as_of.isoformat(), "count": len(items), "items": [i.as_dict() for i in items]}

    return app
