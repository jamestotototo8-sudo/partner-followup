"""GET /metrics on the invented demo data, checked against figures worked by hand.

The demo numbers are illustrative only. The contacted stage, from
data/demo/stages.csv (all dates 2026), as of 4 December with a 30-day window:

    partner      entered contacted   next stage            stay
    Harborview   10-08               responded 10-13       5 days
    Northgate    10-12               responded 10-15       3
    Lumen        10-20               lost 11-17            28
    Tidepool     10-16               responded 10-27       11
    Orbit        11-02               responded 11-05       3
    Kestrel      11-04               (still contacted)     30 so far, censored
    Quarry       11-19               (still contacted)     15 so far, censored
    Summit       11-25               (still contacted)     9 so far, censored
    Pinecrest    11-23               responded 11-30       7

Naive conversion contacted -> responded: 5 of 9 moved on (Harborview,
Northgate, Tidepool, Orbit, Pinecrest), 3 still in the stage.

Matured cohort: entered on or before 11-04 (30 days before 12-04) = Harborview,
Northgate, Lumen, Tidepool, Orbit, Kestrel = 6. Moved on within 30 days:
Harborview, Northgate, Tidepool, Orbit = 4. 4 / 6.

Naive time in contacted, finished stays only: 3 3 5 7 11 28 -> median
(5 + 7) / 2 = 6, mean 57 / 6 = 9.5.

Kaplan-Meier, 9 stays:
    day 3:  2 exits of 9 at risk  -> 7/9
    day 5:  1 of 7                -> 7/9 * 6/7 = 2/3
    day 7:  1 of 6                -> 2/3 * 5/6 = 5/9  (above one half)
    day 9:  Summit censored, no exit
    day 11: 1 of 4                -> 5/9 * 3/4 = 5/12 (below one half) -> median 11

Response rate: 9 partners were written to; 6 replied afterwards (the 5 that
reached responded, plus Summit, which replied on 12-01 without a stage move).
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


def by_step(body):
    return {(r["from_stage"], r["to_stage"]): r for r in body["conversion"]}


def by_stage(body):
    return {r["stage"]: r for r in body["time_in_stage"]}


def test_contacted_step_side_by_side(client):
    r = client.get("/metrics", params={"as_of": "2026-12-04"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["as_of"] == "2026-12-04"
    assert body["window_days"] == 30
    step = by_step(body)[("contacted", "responded")]
    assert step["naive"] == {"entered": 9, "moved_on": 5, "still_in_stage": 3,
                             "conversion": pytest.approx(5 / 9)}
    assert step["censoring_aware"] == {"matured": 6, "converted_in_window": 4,
                                       "conversion": pytest.approx(4 / 6)}


def test_contacted_time_side_by_side(client):
    body = client.get("/metrics", params={"as_of": "2026-12-04"}).json()
    contacted = by_stage(body)["contacted"]
    assert contacted["naive"] == {"finished_stays": 6, "open_stays": 3,
                                  "median_days": 6, "mean_days": pytest.approx(9.5)}
    assert contacted["censoring_aware"] == {"stays": 9, "censored": 3, "km_median_days": 11}


def test_steps_and_stages_in_pipeline_order(client):
    body = client.get("/metrics", params={"as_of": "2026-12-04"}).json()
    assert list(by_step(body)) == [
        ("identified", "researched"), ("researched", "contacted"), ("contacted", "responded"),
        ("responded", "meeting"), ("meeting", "proposal"), ("proposal", "won")]
    assert list(by_stage(body)) == ["identified", "researched", "contacted", "responded",
                                    "meeting", "proposal", "parked"]


def test_parked_median_not_reached(client):
    # Brightline is the only parked partner and is still parked: one censored stay,
    # no exit, so survival never falls and there is no median in either version.
    parked = by_stage(client.get("/metrics", params={"as_of": "2026-12-04"}).json())["parked"]
    assert parked["naive"]["median_days"] is None
    assert parked["censoring_aware"] == {"stays": 1, "censored": 1, "km_median_days": None}


def test_response_rate(client):
    rr = client.get("/metrics").json()["response_rate"]
    assert rr == {"contacted_partners": 9, "responded_partners": 6,
                  "response_rate": pytest.approx(6 / 9)}


def test_default_as_of_is_last_stage_date(client):
    # The last stage moves in stages.csv are Cedar and Pine (researched) and
    # Pinecrest (responded), both on 2026-11-30.
    assert client.get("/metrics").json()["as_of"] == "2026-11-30"


def test_earlier_as_of_only_changes_censoring_aware_side(client):
    # On 2026-10-31 with a 7-day window, partners that entered contacted by 10-24
    # are matured: Harborview 10-08, Northgate 10-12, Tidepool 10-16, Lumen 10-20.
    # Harborview (5 days) and Northgate (3) moved on within 7 days; Tidepool took 11.
    # The naive side still reads the whole database.
    body = client.get("/metrics", params={"as_of": "2026-10-31", "window": 7}).json()
    step = by_step(body)[("contacted", "responded")]
    assert step["censoring_aware"] == {"matured": 4, "converted_in_window": 2,
                                       "conversion": pytest.approx(0.5)}
    assert step["naive"]["entered"] == 9


@pytest.mark.parametrize("window", [0, -5])
def test_window_must_be_positive(client, window):
    assert client.get("/metrics", params={"window": window}).status_code == 422


def test_empty_database(tmp_path):
    client = TestClient(create_app(tmp_path / "empty.db"))
    body = client.get("/metrics").json()
    assert body["as_of"] is None
    assert all(r["naive"]["conversion"] is None for r in body["conversion"])
    assert all(r["censoring_aware"]["conversion"] is None for r in body["conversion"])
    assert body["response_rate"]["contacted_partners"] == 0
