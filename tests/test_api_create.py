"""Adding partners and logging contacts through the API, on the invented demo data."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partner_followup.api import create_app
from partner_followup.cli import main
from partner_followup.db import connect
from partner_followup.importer import import_partners

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
HEADER = "name,domain,category,region,audience_size,has_partner_program,warm_intro,owner,created_on,tags\n"

JUNIPER = {
    "name": "Juniper Robotics Club", "domain": "juniper-robotics.example",
    "category": "university_club", "region": "Boston", "audience_size": 450,
    "has_partner_program": False, "warm_intro": True, "owner": "kb",
    "created_on": "2026-12-04", "tags": ["students"],
}


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    return TestClient(create_app(db))


def _messages(response) -> dict[str, str]:
    return {e["loc"][-1]: e["msg"] for e in response.json()["detail"]}


def test_create_partner_scores_it_and_lists_it(client):
    r = client.post("/partners", json=JUNIPER)
    assert r.status_code == 201
    body = r.json()
    # university_club 20 + audience 450 (200 to 999 band) 5 + warm intro 15
    # + no programme 0 + Boston is a target region 10 + students 5 = 55
    assert body["fit"]["total"] == 55
    assert [l["points"] for l in body["fit"]["lines"]] == [20, 5, 15, 0, 10, 5]
    assert body["stage"] is None and body["history"] == [] and body["contacts"] == []
    listed = client.get("/partners").json()
    assert len(listed) == 13
    assert {"id": body["id"], "name": "Juniper Robotics Club", "category": "university_club",
            "tags": ["students"], "stage": None, "fit_score": 55} in listed


def test_create_partner_cleans_input_like_the_importer(client):
    messy = {**JUNIPER, "name": "  Juniper Robotics Club ", "domain": "Juniper-Robotics.EXAMPLE",
             "category": "University_Club", "audience_size": "1,200", "warm_intro": "yes",
             "has_partner_program": "no", "tags": ["Students", " students ", ""]}
    body = client.post("/partners", json=messy).json()
    assert body["name"] == "Juniper Robotics Club"
    assert body["domain"] == "juniper-robotics.example"
    assert body["category"] == "university_club"
    assert body["audience_size"] == 1200
    assert body["warm_intro"] is True and body["has_partner_program"] is False
    assert body["tags"] == ["students"]


def test_duplicate_domain_is_409_whatever_the_case(client):
    assert client.post("/partners", json=JUNIPER).status_code == 201
    again = client.post("/partners", json={**JUNIPER, "name": "Another name",
                                           "domain": "JUNIPER-robotics.example"})
    assert again.status_code == 409
    assert "juniper-robotics.example" in again.json()["detail"]
    assert "Juniper Robotics Club" in again.json()["detail"]
    # a demo partner loaded from CSV counts too
    kestrel = client.post("/partners", json={**JUNIPER, "domain": "kestrel-launch.example"})
    assert kestrel.status_code == 409 and "id 10" in kestrel.json()["detail"]
    assert len(client.get("/partners").json()) == 13


def test_url_form_of_a_domain_on_file_is_409_too(client):
    r = client.post("/partners", json={**JUNIPER, "domain": "https://www.Kestrel-Launch.example/apply"})
    assert r.status_code == 409 and "id 10" in r.json()["detail"]
    stored = client.post("/partners", json={**JUNIPER, "domain": "https://www.juniper-robotics.example/"})
    assert stored.status_code == 201 and stored.json()["domain"] == "juniper-robotics.example"



def test_invalid_partner_is_422_with_a_message_per_field(client):
    r = client.post("/partners", json={**JUNIPER, "name": "  ", "domain": "not a domain",
                                       "audience_size": -3, "created_on": "05/01/2026",
                                       "warm_intro": "maybe", "warmintro": True})
    assert r.status_code == 422
    msgs = _messages(r)
    assert "name is blank" in msgs["name"]
    assert "domain 'not a domain' is not a web domain like name.example" in msgs["domain"]
    assert "audience_size -3 is negative" in msgs["audience_size"]
    assert "created_on '05/01/2026' is not a date in YYYY-MM-DD form" in msgs["created_on"]
    assert "warm_intro 'maybe' should be yes or no" in msgs["warm_intro"]
    assert "warmintro" in msgs  # a misspelt field is reported, not ignored
    assert client.post("/partners", json={"name": "No domain"}).status_code == 422
    assert len(client.get("/partners").json()) == 12


@pytest.mark.parametrize("field, value", [
    ("domain", "acme"),
    ("audience_size", "lots"),
    ("created_on", "2026-13-01"),
    ("has_partner_program", "sometimes"),
    ("category", ""),
])
def test_api_and_csv_refuse_the_same_value_with_the_same_words(client, tmp_path, field, value):
    row = {**JUNIPER, "tags": "students", "has_partner_program": "no", "warm_intro": "yes",
           "audience_size": "450", field: value}
    csv = tmp_path / "p.csv"
    csv.write_text(HEADER + ",".join(str(row[c]) for c in HEADER.strip().split(",")) + "\n")
    report = import_partners(connect(), csv)
    assert len(report.rejected) == 1
    csv_reason = report.rejected[0][1]
    r = client.post("/partners", json={**JUNIPER, field: value})
    assert r.status_code == 422
    assert csv_reason in _messages(r)[field]


def test_contact_for_missing_partner_is_404(client):
    r = client.post("/partners/9999/contacts",
                    json={"contacted_on": "2026-12-04", "channel": "email", "direction": "out"})
    assert r.status_code == 404
    assert r.json()["detail"] == "no partner with id 9999"


def test_invalid_contact_is_422(client):
    r = client.post("/partners/10/contacts",
                    json={"contacted_on": "4 Dec", "channel": "Fax", "direction": "sideways"})
    assert r.status_code == 422
    msgs = _messages(r)
    assert "channel 'Fax' is not one of call, email, event, linkedin, meeting" in msgs["channel"]
    assert "direction 'sideways' should be in or out" in msgs["direction"]
    assert "contacted_on '4 Dec' is not a date in YYYY-MM-DD form" in msgs["contacted_on"]


def test_logged_reply_puts_partner_in_queue_at_once(client):
    # Kestrel is 'contacted'; before the reply it is 11 business days overdue.
    r = client.post("/partners/10/contacts", json={
        "contacted_on": "2026-12-04", "channel": "Email", "direction": "IN",
        "summary": " replied; asked for a call next week "})
    assert r.status_code == 201
    logged = r.json()
    assert logged["partner_id"] == 10 and logged["channel"] == "email" and logged["direction"] == "in"
    assert logged["summary"] == "replied; asked for a call next week"
    queue = client.get("/followups", params={"as_of": "2026-12-04"}).json()
    kestrel = next(i for i in queue["items"] if i["name"] == "Kestrel Launch Lab")
    assert kestrel["due_on"] == "2026-12-04"
    assert kestrel["business_days_overdue"] == 0
    assert kestrel["reason"].startswith("reply received on 2026-12-04 by email")
    # logging the same contact again is refused and changes nothing
    again = client.post("/partners/10/contacts", json={
        "contacted_on": "2026-12-04", "channel": "email", "direction": "in",
        "summary": "replied; asked for a call next week"})
    assert again.status_code == 409
    assert len(client.get("/partners/10").json()["contacts"]) == 3


def test_logged_outreach_restarts_the_clock(client):
    # Quarry Street was last emailed Thu 19 Nov and fell due Fri 27 Nov.
    before = client.get("/followups", params={"as_of": "2026-12-04"}).json()
    assert "Quarry Street Accelerator" in {i["name"] for i in before["items"]}
    # A new email on Mon 30 Nov: + 5 business days = Mon 7 Dec, so not due on Fri 4 Dec.
    assert client.post("/partners/4/contacts", json={
        "contacted_on": "2026-11-30", "channel": "email", "direction": "out",
        "summary": "second follow-up"}).status_code == 201
    after = client.get("/followups", params={"as_of": "2026-12-04"}).json()
    assert after["count"] == before["count"] - 1
    due = client.get("/followups", params={"as_of": "2026-12-07"}).json()
    quarry = next(i for i in due["items"] if i["name"] == "Quarry Street Accelerator")
    assert quarry["due_on"] == "2026-12-07" and quarry["business_days_overdue"] == 0


def test_new_partner_reaches_the_queue_without_a_csv(client):
    pid = client.post("/partners", json=JUNIPER).json()["id"]
    for stage in ("identified", "researched"):
        assert client.post(f"/partners/{pid}/stage",
                           json={"stage": stage, "on": "2026-12-04"}).status_code == 200
    # researched waits 2 business days: Fri 4 Dec -> Mon 7 (1) -> Tue 8 Dec (2).
    assert "Juniper Robotics Club" not in {
        i["name"] for i in client.get("/followups", params={"as_of": "2026-12-07"}).json()["items"]}
    items = client.get("/followups", params={"as_of": "2026-12-08"}).json()["items"]
    juniper = next(i for i in items if i["name"] == "Juniper Robotics Club")
    assert juniper["due_on"] == "2026-12-08" and juniper["fit_score"] == 55


def test_create_examples_on_docs_page_are_accepted(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert schemas["NewPartner"]["examples"][0] == JUNIPER
    assert client.post("/partners", json=schemas["NewPartner"]["examples"][0]).status_code == 201
    contact = schemas["NewContact"]["examples"][0]
    assert client.post("/partners/10/contacts", json=contact).status_code == 201
    assert schemas["NewContact"]["properties"]["channel"]["enum"] == [
        "call", "email", "event", "linkedin", "meeting"]


def test_audience_too_large_to_store_is_422_not_500(client):
    # 2**63 is one more than SQLite's largest whole number; it used to fail in the INSERT.
    r = client.post("/partners", json={**JUNIPER, "audience_size": 2**63})
    assert r.status_code == 422
    assert "audience_size 9223372036854775808 is too large to store" in _messages(r)["audience_size"]
    assert len(client.get("/partners").json()) == 12


@pytest.mark.parametrize("partner_id", [2**63, -(2**63) - 1])
def test_partner_id_too_large_for_sqlite_is_404_not_500(tmp_path, partner_id):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    client = TestClient(create_app(db), raise_server_exceptions=False)
    note = {"on": "2026-12-04", "note": "checked"}
    for r in [client.get(f"/partners/{partner_id}"),
              client.get(f"/partners/{partner_id}/followup/history"),
              client.post(f"/partners/{partner_id}/followup/done", json=note),
              client.post(f"/partners/{partner_id}/contacts",
                          json={"contacted_on": "2026-12-04", "channel": "email",
                                "direction": "out", "summary": "hello"})]:
        assert r.status_code == 404, (r.request.url, r.status_code)
        assert r.json()["detail"] == f"no partner with id {partner_id}"
