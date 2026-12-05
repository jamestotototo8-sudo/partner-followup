"""Marking follow-ups done and snoozing them through the API, on the invented demo data.

Kestrel Launch Lab (id 10) is in 'contacted' with its last outreach on Wednesday
11 November, so it fell due on Wednesday 18 November and is in the queue on
Friday 4 December, when the demo queue holds 8 partners.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partner_followup.api import create_app
from partner_followup.cli import main

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
KESTREL = 10


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    return TestClient(create_app(db))


def _queue(client, day: str) -> dict[int, dict]:
    return {i["partner_id"]: i for i in client.get("/followups", params={"as_of": day}).json()["items"]}


def test_snoozed_to_saturday_returns_on_monday(client):
    assert KESTREL in _queue(client, "2026-12-04") and len(_queue(client, "2026-12-04")) == 8
    r = client.post(f"/partners/{KESTREL}/followup/snooze",
                    json={"on": "2026-12-04", "until": "2026-12-12", "note": "their board meets on 10 December"})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "partner_id": KESTREL, "action": "snoozed", "acted_on": "2026-12-04",
                        "due_on": "2026-11-18", "snooze_until": "2026-12-12", "back_on": "2026-12-14",
                        "note": "their board meets on 10 December"}
    assert len(_queue(client, "2026-12-04")) == 7
    for day in ("2026-12-04", "2026-12-11", "2026-12-12", "2026-12-13"):
        assert KESTREL not in _queue(client, day)
    item = _queue(client, "2026-12-14")[KESTREL]
    assert item["due_on"] == "2026-12-14" and item["business_days_overdue"] == 0
    assert item["snoozed_until"] == "2026-12-12"
    assert item["reason"].endswith("snoozed on 2026-12-04 until 2026-12-12 (their board meets on 10 December)")


def test_done_stays_out_until_a_contact_is_logged(client):
    r = client.post(f"/partners/{KESTREL}/followup/done", json={"on": "2026-12-04", "note": "sent the case study"})
    assert r.status_code == 201 and r.json()["back_on"] is None
    for day in ("2026-12-04", "2026-12-18", "2027-02-01"):
        assert KESTREL not in _queue(client, day)
    # The follow-up email is logged on Monday 7 December: due again five business
    # days later, Monday 14 December.
    r = client.post(f"/partners/{KESTREL}/contacts",
                    json={"contacted_on": "2026-12-07", "channel": "email", "direction": "out",
                          "summary": "follow-up 2 with case study"})
    assert r.status_code == 201
    assert KESTREL not in _queue(client, "2026-12-11")
    item = _queue(client, "2026-12-14")[KESTREL]
    assert item["due_on"] == "2026-12-14" and item["last_contact"] == "2026-12-07"
    assert item["snoozed_until"] is None


def test_history_lists_every_action_in_order(client):
    client.post(f"/partners/{KESTREL}/followup/snooze",
                json={"on": "2026-12-04", "until": "2026-12-12", "note": "board meeting"})
    client.post(f"/partners/{KESTREL}/followup/done", json={"on": "2026-12-14"})
    hist = client.get(f"/partners/{KESTREL}/followup/history").json()
    assert [(h["action"], h["acted_on"], h["due_on"], h["back_on"]) for h in hist] == [
        ("snoozed", "2026-12-04", "2026-11-18", "2026-12-14"),
        ("done", "2026-12-14", "2026-12-14", None),
    ]
    assert client.get("/partners/11/followup/history").json() == []


def test_refusals(client):
    # Not in the queue: Riverbend Makers Hub is only 'identified', which has no follow-up.
    riverbend = next(p["id"] for p in client.get("/partners").json() if p["name"] == "Riverbend Makers Hub")
    r = client.post(f"/partners/{riverbend}/followup/done", json={"on": "2026-12-04"})
    assert r.status_code == 409 and "not in the follow-up queue on 2026-12-04" in r.json()["detail"]
    # Already done: nothing left to act on.
    client.post(f"/partners/{KESTREL}/followup/done", json={"on": "2026-12-04"})
    assert client.post(f"/partners/{KESTREL}/followup/done", json={"on": "2026-12-07"}).status_code == 409
    # Unknown partner.
    assert client.post("/partners/999/followup/done", json={"on": "2026-12-04"}).status_code == 404
    assert client.get("/partners/999/followup/history").status_code == 404


@pytest.mark.parametrize("body, field, message", [
    ({"on": "2026-12-04", "until": "2026-12-04", "note": "x"}, "body", "must be after on 2026-12-04"),
    ({"on": "2026-12-04", "until": "2026-12-09", "note": "  "}, "note", "needs a note"),
    ({"on": "2026-12-04", "note": "x"}, "until", "Field required"),
    ({"on": "2026-12-04", "until": "2026-12-09", "note": "x", "reason": "x"}, "reason", "Extra inputs"),
])
def test_bad_snooze_is_422(client, body, field, message):
    r = client.post(f"/partners/{KESTREL}/followup/snooze", json=body)
    assert r.status_code == 422
    [error] = r.json()["detail"]
    assert error["loc"][-1] == field and message in error["msg"]
    assert client.get(f"/partners/{KESTREL}/followup/history").json() == []
