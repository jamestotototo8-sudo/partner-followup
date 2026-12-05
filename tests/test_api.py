"""End to end: seed the invented demo data, then call the API like a user would."""

import json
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


def test_followup_queue_for_a_fixed_day(client):
    body = client.get("/followups", params={"as_of": "2026-12-04"}).json()
    assert body["as_of"] == "2026-12-04"
    assert body["count"] == 8
    first = body["items"][0]
    # Kestrel: last outreach Wed 11 Nov + 5 business days = Wed 18 Nov;
    # 19 Nov .. 4 Dec holds 12 weekdays, minus Thanksgiving (Thu 26 Nov) = 11.
    assert first["name"] == "Kestrel Launch Lab"
    assert first["due_on"] == "2026-11-18"
    assert first["business_days_overdue"] == 11
    assert first["days_since_last_contact"] == 23
    assert sum(l["points"] for l in first["fit_lines"]) == first["fit_score"] == 50
    names = {i["name"] for i in body["items"]}
    assert "Harborview Founders Collective" not in names  # won
    assert "Riverbend Makers Hub" not in names  # identified only, no follow-up rule


def test_partner_detail_has_breakdown_history_and_contacts(client):
    partners = client.get("/partners").json()
    assert len(partners) == 12
    harbor = next(p for p in partners if p["name"].startswith("Harborview"))
    # accelerator 25 + audience 6200 20 + warm 15 + programme 10 + Bay Area 10
    # + tags founders 5 + fintech 10 = 95
    assert harbor["stage"] == "won" and harbor["fit_score"] == 95
    detail = client.get(f"/partners/{harbor['id']}").json()
    assert [h["stage"] for h in detail["history"]][-1] == "won"
    assert len(detail["contacts"]) == 5
    assert detail["fit"]["max_total"] == 100


def test_stage_move_through_api(client):
    partners = client.get("/partners").json()
    river = next(p for p in partners if p["name"] == "Riverbend Makers Hub")
    bad = client.post(f"/partners/{river['id']}/stage", json={"stage": "won", "on": "2026-12-04"})
    assert bad.status_code == 409 and "cannot move" in bad.json()["detail"]
    ok = client.post(f"/partners/{river['id']}/stage", json={"stage": "researched", "on": "2026-12-04"})
    assert ok.status_code == 200 and ok.json()["stage"] == "researched"
    assert client.get("/partners/9999").status_code == 404


def test_seed_refuses_to_overwrite(tmp_path, capsys):
    db = tmp_path / "x.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 1
    assert main(["seed", "--db", str(db), "--folder", str(DEMO), "--replace"]) == 0
    out = capsys.readouterr().out
    assert "partners.csv: 12 rows, 12 inserted" in out


def test_followups_command_reads_a_team_config(tmp_path, capsys):
    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    team = tmp_path / "team.toml"
    # Only the contacted stage is followed up, after 3 business days, with no holidays.
    team.write_text('[waits]\ncontacted = { days = 3, action = "chase the reply" }\n')
    capsys.readouterr()
    assert main(["followups", "--db", str(db), "--as-of", "2026-12-04", "--json",
                 "--followups-config", str(team)]) == 0
    items = json.loads(capsys.readouterr().out)
    kestrel = next(i for i in items if i["name"] == "Kestrel Launch Lab")
    # Wed 11 Nov + 3 = Mon 16 Nov; 17 Nov .. 4 Dec = 14 weekdays, Thanksgiving counts here.
    assert kestrel["due_on"] == "2026-11-16"
    assert kestrel["business_days_overdue"] == 14
    assert {i["stage"] for i in items} == {"contacted"}


def test_openapi_schema_names_real_fields(client):
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    ok = spec["paths"]["/followups"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert ok == {"$ref": "#/components/schemas/FollowUpQueue"}
    assert {"due_on", "business_days_overdue", "fit_lines", "reason"} <= set(schemas["FollowUpItem"]["properties"])
    assert {"fit", "history", "contacts", "warm_intro"} <= set(schemas["PartnerDetail"]["properties"])
    # no endpoint answers with an untyped object any more
    for path, ops in spec["paths"].items():
        for op in ops.values():
            for status, resp in op["responses"].items():
                schema = resp.get("content", {}).get("application/json", {}).get("schema", {})
                assert schema.get("additionalProperties") is None, (path, status)


def _no_nulls(value):
    # FastAPI leaves null fields out of the examples it publishes in openapi.json.
    if isinstance(value, dict):
        return {k: _no_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_no_nulls(v) for v in value]
    return value


def test_docs_examples_are_what_the_demo_data_returns(client):
    """The worked examples on /docs were copied from real responses; keep them true."""
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    kestrel = client.get("/partners/10").json()
    assert schemas["PartnerDetail"]["examples"][0] == _no_nulls(kestrel)
    summary = next(p for p in client.get("/partners").json() if p["id"] == 10)
    assert schemas["PartnerSummary"]["examples"][0] == _no_nulls(summary)
    queue = client.get("/followups", params={"as_of": "2026-12-04"}).json()
    example = schemas["FollowUpQueue"]["examples"][0]
    assert example["count"] == queue["count"] and example["items"][0] == _no_nulls(queue["items"][0])
    moved = client.post("/partners/11/stage", json={"stage": "researched", "on": "2026-12-04"}).json()
    assert schemas["StageMoveResult"]["examples"][0] == _no_nulls(moved)
