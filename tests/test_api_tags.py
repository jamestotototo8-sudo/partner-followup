"""Adding and removing tags through the API, and how that moves a partner between segments.

Kestrel Launch Lab (invented) starts with the tag founders and a fit score of 50:
accelerator 25 + audience 700 5 + warm intro 15 + tags founders 5.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partner_followup.api import create_app
from partner_followup.cli import main

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    return TestClient(create_app(db))


def names(client, **params):
    return {p["name"].split()[0] for p in client.get("/partners", params=params).json()}


def kestrel_id(client):
    return next(p["id"] for p in client.get("/partners").json() if p["name"] == "Kestrel Launch Lab")


def test_add_tag_changes_segment_and_score(client):
    pid = kestrel_id(client)
    r = client.post(f"/partners/{pid}/tags", json={"tags": ["FinTech", " founders "]})
    assert r.status_code == 200
    body = r.json()
    # founders was already there; fintech is stored in lower case.
    assert body["tags"] == ["fintech", "founders"]
    # Tags line goes from founders 5 to fintech 10 + founders 5 = 15, so 50 + 10 = 60.
    assert body["fit"]["total"] == 60
    assert "Kestrel" in names(client, tag="fintech", min_fit=60)


def test_remove_tag_is_case_insensitive(client):
    pid = kestrel_id(client)
    r = client.delete(f"/partners/{pid}/tags/FOUNDERS")
    assert r.status_code == 200
    assert r.json()["tags"] == [] and r.json()["fit"]["total"] == 45
    assert "Kestrel" not in names(client, tag="founders")
    again = client.delete(f"/partners/{pid}/tags/founders")
    assert again.status_code == 404 and "has no tag 'founders'" in again.json()["detail"]


def test_tag_endpoints_refuse_bad_input(client):
    pid = kestrel_id(client)
    assert client.post(f"/partners/{pid}/tags", json={"tags": []}).status_code == 422
    assert client.post(f"/partners/{pid}/tags", json={"tags": ["  "]}).status_code == 422
    semi = client.post(f"/partners/{pid}/tags", json={"tags": ["a;b"]})
    assert semi.status_code == 422 and "contains ';'" in semi.text
    assert client.post(f"/partners/{pid}/tags", json={"tag": "b2b"}).status_code == 422
    assert client.post("/partners/9999/tags", json={"tags": ["b2b"]}).status_code == 404
    assert client.delete("/partners/9999/tags/b2b").status_code == 404
