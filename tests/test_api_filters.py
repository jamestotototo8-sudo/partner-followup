"""Segment filters on GET /partners and GET /followups, and the tag endpoints.

Every expected count below was worked out by hand from data/demo/partners.csv
and stages.csv. Fit scores of the twelve invented demo partners under
fit_score.toml (category + audience + warm intro + programme + region + tags):

    owner kb                                          owner jr
    Harborview Founders  95  won        f,fo          Quarry Street   72  contacted  b2b,f
    Northgate Fintech    65  proposal   f,st          Brightline Dev  35  parked     -
    Lumen Coworking      42  lost       fo            Tidepool Media  40  meeting    b2b
    Kestrel Launch Lab   50  contacted  fo            Cedar and Pine  35  researched st
    Riverbend Makers     10  identified -             Summit Student  52  contacted  fo,st
    Pinecrest Angels     55  responded  f,fo          Orbit B2B       65  lost       b2b,f

    f = fintech, fo = founders, st = students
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
    r = client.get("/partners", params=params)
    assert r.status_code == 200, r.text
    return {p["name"].split()[0] for p in r.json()}


def test_no_filter_lists_all_twelve(client):
    assert len(names(client)) == 12


def test_tag_filter_is_case_insensitive(client):
    fintech = {"Harborview", "Northgate", "Quarry", "Orbit", "Pinecrest"}
    assert names(client, tag="fintech") == fintech
    assert names(client, tag="FinTech") == fintech
    assert names(client, tag="  FINTECH ") == fintech


def test_repeated_tag_means_all_of_them(client):
    # fintech (5) and founders (5) overlap in Harborview and Pinecrest only.
    assert names(client, tag=["fintech", "founders"]) == {"Harborview", "Pinecrest"}
    assert names(client, tag=["students", "b2b"]) == set()


def test_stage_filter(client):
    assert names(client, stage="contacted") == {"Quarry", "Summit", "Kestrel"}
    assert names(client, stage="Lost") == {"Lumen", "Orbit"}
    assert names(client, stage="won") == {"Harborview"}


def test_min_fit_includes_the_boundary(client):
    # Scores of 50 or more: 95, 72, 65, 65, 55, 52, 50. Kestrel is exactly 50.
    at_50 = names(client, min_fit=50)
    assert at_50 == {"Harborview", "Quarry", "Northgate", "Orbit", "Pinecrest", "Summit", "Kestrel"}
    assert names(client, min_fit=51) == at_50 - {"Kestrel"}
    assert len(names(client, min_fit=0)) == 12
    assert names(client, min_fit=101) == set()


def test_owner_filter_is_case_insensitive(client):
    jr = {"Quarry", "Brightline", "Tidepool", "Cedar", "Summit", "Orbit"}
    assert names(client, owner="jr") == jr
    assert names(client, owner="JR") == jr
    assert len(names(client, owner="kb")) == 6
    assert names(client, owner="nobody") == set()


def test_filters_combine_with_and(client):
    # fintech partners scoring 60 or more: Harborview 95, Quarry 72, Northgate 65,
    # Orbit 65; Pinecrest (55) drops out.
    assert names(client, tag="fintech", min_fit=60) == {"Harborview", "Quarry", "Northgate", "Orbit"}
    # contacted (Quarry, Summit, Kestrel) and owner jr (drops Kestrel) and 50+ (all stay).
    assert names(client, stage="contacted", owner="jr", min_fit=50) == {"Quarry", "Summit"}
    # Add tag founders: Quarry has no founders tag.
    assert names(client, stage="contacted", owner="jr", min_fit=50, tag="founders") == {"Summit"}
    assert names(client, tag="students", stage="won") == set()


@pytest.mark.parametrize("params, message", [
    ({"stage": "negotiation"}, "is not one of"),
    ({"tag": " "}, "tag must not be blank"),
    ({"owner": ""}, "owner must not be blank"),
    ({"min_fit": -5}, "is negative"),
])
def test_bad_filters_are_refused(client, params, message):
    r = client.get("/partners", params=params)
    assert r.status_code == 422 and message in r.json()["detail"]


def queue_names(client, **params):
    body = client.get("/followups", params={"as_of": "2026-12-04", **params}).json()
    assert body["count"] == len(body["items"])
    return [i["name"].split()[0] for i in body["items"]]


def test_followups_filter_by_owner_and_min_fit_keeps_the_order(client):
    # The full queue on 4 Dec, most overdue first (see test_api.py): Kestrel 50 kb,
    # Northgate 65 kb, Quarry 72 jr, Tidepool 40 jr, Summit 52 jr, Pinecrest 55 kb,
    # Brightline 35 jr, Cedar 35 jr.
    full = queue_names(client)
    assert len(full) == 8
    assert queue_names(client, owner="kb") == ["Kestrel", "Northgate", "Pinecrest"]
    assert queue_names(client, owner="Jr") == ["Quarry", "Tidepool", "Summit", "Brightline", "Cedar"]
    assert queue_names(client, min_fit=50) == ["Kestrel", "Northgate", "Quarry", "Summit", "Pinecrest"]
    assert queue_names(client, owner="jr", min_fit=50) == ["Quarry", "Summit"]
    assert queue_names(client, owner="kb", min_fit=60) == ["Northgate"]
    assert client.get("/followups", params={"as_of": "2026-12-04", "min_fit": -1}).status_code == 422
