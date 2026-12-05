import json
from collections import defaultdict
from pathlib import Path

from partner_followup.bpi import Event, case_number, freeze_at, load_events, open_log, parse_xes, write_csv

HERE = Path(__file__).resolve().parent
EXTRACT = HERE.parent / "data" / "extract"


def test_parse_keeps_only_application_events_and_converts_to_utc():
    with open_log(HERE / "fixtures" / "tiny_log.xes") as f:
        cases = list(parse_xes(f))
    assert cases == [
        [Event("Application_100", 1, "A_Create Application", "2016-01-04T08:00:00Z"),  # 09:00 +01:00
         Event("Application_100", 2, "A_Submitted", "2016-01-04T09:10:00Z")],
        [Event("Application_250", 1, "A_Pending", "2016-02-03T12:00:00Z")],
    ]


def test_csv_round_trip(tmp_path):
    events = [Event("Application_5", 1, "A_Create Application", "2016-01-04T08:00:00Z")]
    assert write_csv(events, tmp_path / "e.csv") == 1
    assert load_events(tmp_path / "e.csv") == events


def test_case_number():
    assert case_number("Application_652823628") == 652823628


def test_cached_sample_matches_its_manifest():
    events = load_events(EXTRACT / "bpi2017_sample.csv")
    manifest = json.loads((EXTRACT / "bpi2017_manifest.json").read_text())
    assert len(events) == manifest["sample_events"]
    assert len({e.case_id for e in events}) == manifest["sample_cases"]
    assert all(case_number(e.case_id) % 50 == 0 for e in events)


def test_cached_sample_cases_start_with_creation_and_are_in_time_order():
    by_case = defaultdict(list)
    for e in load_events(EXTRACT / "bpi2017_sample.csv"):
        by_case[e.case_id].append(e)
    for events in by_case.values():
        assert events[0].activity == "A_Create Application"
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        assert all(a.timestamp <= b.timestamp for a, b in zip(events, events[1:]))


def test_freeze_uses_no_event_after_the_cutoff():
    events = load_events(EXTRACT / "bpi2017_sample.csv")
    cutoff = "2016-06-30T23:59:59Z"
    frozen = freeze_at(events, cutoff)
    assert frozen and all(e.timestamp <= cutoff for e in frozen)
    assert len(frozen) < len(events)
    # everything at or before the cutoff is kept
    assert len(frozen) == sum(1 for e in events if e.timestamp <= cutoff)
