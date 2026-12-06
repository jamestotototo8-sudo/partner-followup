"""The API is split in two: api_models.py holds the request and response models,
api.py holds the routes. These tests pin that split down and check that it
changed nothing a client can see.

The route table below was written by hand from the endpoint list in the README
and the decorators in api.py; it is the contract the /docs page shows.
"""

from __future__ import annotations

import ast
import typing
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from partner_followup import api_models
from partner_followup.api import create_app
from partner_followup.importer import RowError, clean_domain

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "partner_followup"

ROUTES = {
    ("GET", "/partners"): "list[PartnerSummary]",
    ("POST", "/partners"): "PartnerDetail",
    ("POST", "/partners/{partner_id}/contacts"): "LoggedContact",
    ("POST", "/partners/{partner_id}/tags"): "PartnerDetail",
    ("DELETE", "/partners/{partner_id}/tags/{tag}"): "PartnerDetail",
    ("GET", "/partners/{partner_id}"): "PartnerDetail",
    ("POST", "/partners/{partner_id}/stage"): "StageMoveResult",
    ("POST", "/partners/{partner_id}/followup/done"): "TaskAction",
    ("POST", "/partners/{partner_id}/followup/snooze"): "TaskAction",
    ("GET", "/partners/{partner_id}/followup/history"): "list[TaskAction]",
    ("GET", "/followups"): "FollowUpQueue",
    ("GET", "/metrics"): "PipelineMetrics",
    ("GET", "/export/weekly.xlsx"): None,
    ("GET", "/export/{file}"): None,
}


def _name(model) -> str | None:
    if model is None:
        return None
    if typing.get_origin(model) is list:
        return f"list[{typing.get_args(model)[0].__name__}]"
    return model.__name__


def test_every_route_answers_with_the_model_written_down_here(tmp_path):
    app = create_app(tmp_path / "x.db")
    found = {}
    for route in app.routes:
        if route.path in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"):
            continue
        for method in route.methods:
            found[(method, route.path)] = _name(route.response_model)
    assert found == ROUTES


def test_response_models_come_from_api_models(tmp_path):
    app = create_app(tmp_path / "x.db")
    for route in app.routes:
        model = getattr(route, "response_model", None)
        if model is None:
            continue
        inner = typing.get_args(model)[0] if typing.get_origin(model) is list else model
        assert inner.__module__ == "partner_followup.api_models", route.path


def test_api_py_defines_no_models():
    """A model added to api.py would put the two halves back together."""
    tree = ast.parse((PACKAGE / "api.py").read_text(encoding="utf-8"))
    classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
    assert classes == []


def test_every_example_on_the_docs_page_fits_its_own_model():
    """Each example is checked by the model it documents, so a renamed field
    cannot leave a stale example behind."""
    checked = 0
    for name in dir(api_models):
        model = getattr(api_models, name)
        if not (isinstance(model, type) and issubclass(model, BaseModel) and model is not BaseModel):
            continue
        extra = model.model_config.get("json_schema_extra") or {}
        for example in extra.get("examples", []):
            model.model_validate(example)
            checked += 1
    # PartnerSummary, PartnerDetail, StageMoveResult, FollowUpQueue, PipelineMetrics,
    # NewPartner, NewTags, NewContact, MarkDone, Snooze, TaskAction: one example each.
    assert checked == 11


def test_kestrel_example_adds_up():
    """The fit lines in the Kestrel example sum to the total shown with them:
    25 + 5 + 15 + 0 + 0 + 5 = 50."""
    assert sum(line["points"] for line in api_models.KESTREL_FIT_LINES) == 50
    detail = api_models.PartnerDetail.model_config["json_schema_extra"]["examples"][0]
    assert detail["fit"]["total"] == 50


def test_new_partner_uses_the_importer_check_for_domain():
    """Same input, same cleaned value and same refusal as the CSV importer."""
    body = api_models.NewPartner(name="A", domain="https://WWW.Juniper.example/", category="media")
    assert body.domain == clean_domain("https://WWW.Juniper.example/") == "juniper.example"
    with pytest.raises(RowError) as csv_error:
        clean_domain("not a domain")
    with pytest.raises(ValidationError) as api_error:
        api_models.NewPartner(name="A", domain="not a domain", category="media")
    assert str(csv_error.value) in str(api_error.value)


def test_tag_with_semicolon_is_refused_in_both_tag_models():
    for make in (lambda: api_models.NewPartner(name="A", domain="a.example", category="x", tags=["a;b"]),
                 lambda: api_models.NewTags(tags=["a;b"])):
        with pytest.raises(ValidationError, match="contains ';'"):
            make()


def test_snooze_must_end_after_it_starts():
    with pytest.raises(ValidationError, match="must be after"):
        api_models.Snooze(on="2026-12-04", until="2026-12-04", note="board meeting")
    ok = api_models.Snooze(on="2026-12-04", until="2026-12-05", note="  board meeting ")
    assert ok.note == "board meeting"


# The two helpers api.py keeps outside create_app, checked on the seeded demo data.

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"


@pytest.fixture
def demo_conn(tmp_path):
    from partner_followup.cli import main
    from partner_followup.db import connect

    db = tmp_path / "demo.db"
    assert main(["seed", "--db", str(db), "--folder", str(DEMO)]) == 0
    conn = connect(db)
    yield conn
    conn.close()


def test_load_partner_returns_the_row_with_sorted_tags(demo_conn):
    from partner_followup.api import load_partner

    # Partner 10 is Kestrel Launch Lab in data/demo/partners.csv, tag founders.
    rec = load_partner(demo_conn, 10)
    assert (rec["name"], rec["domain"], rec["audience_size"], rec["tags"]) == \
        ("Kestrel Launch Lab", "kestrel-launch.example", 700, ["founders"])


@pytest.mark.parametrize("partner_id", [0, 999, 2**63, -2**63 - 1])
def test_load_partner_answers_none_for_an_id_not_on_file(demo_conn, partner_id):
    from partner_followup.api import load_partner

    assert load_partner(demo_conn, partner_id) is None


def test_partner_record_is_the_row_insert_partner_stores():
    from partner_followup.api import partner_record

    body = api_models.NewPartner(name=" Juniper Robotics Club ", domain="Juniper-Robotics.example",
                                 category="University_Club", region=" ", audience_size="450",
                                 warm_intro="yes", created_on="2026-12-04")
    assert partner_record(body) == {
        "partner_key": "juniper-robotics.example", "name": "Juniper Robotics Club",
        "domain": "juniper-robotics.example", "category": "university_club", "region": None,
        "audience_size": 450, "has_partner_program": 0, "warm_intro": 1, "owner": None,
        "created_on": "2026-12-04",
    }
