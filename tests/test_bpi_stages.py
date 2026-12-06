"""The BPI 2017 status-to-stage mapping, checked on hand-written cases, the
hand-written XES fixture and the committed 651-case sample."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from partner_followup import censoring, metrics
from partner_followup.bpi import Event, freeze_at, load_events, open_log, parse_xes
from partner_followup.bpi_stages import (
    BPI_LINE, BPI_TIMED, OUTCOMES, STAGE_OF, CaseHistory, StageEntry, load_database, map_case,
    map_cases, offer_cancellations, outcome_counts, reached_counts,
)
from partner_followup.cli import main
from partner_followup.db import connect

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "data" / "extract" / "bpi2017_sample.csv"
ORDER = {s: i for i, s in enumerate(BPI_LINE[:-1])}


def case(*rows: tuple[str, str], case_id: str = "Application_1") -> list[Event]:
    return [Event(case_id, i, act, ts) for i, (act, ts) in enumerate(rows, start=1)]


def test_every_status_in_the_log_header_has_a_stage():
    # the ten A_ activities the BPI 2017 header lists
    assert set(STAGE_OF) == {
        "A_Create Application", "A_Submitted", "A_Concept", "A_Accepted", "A_Complete",
        "A_Validating", "A_Incomplete", "A_Pending", "A_Denied", "A_Cancelled",
    }
    assert set(STAGE_OF.values()) == set(BPI_LINE) | {"lost"}


def test_won_after_a_document_loop():
    # Validating -> Incomplete -> Validating is one validating stay, entered at the first Validating
    h = map_case(case(
        ("A_Create Application", "2016-01-04T10:31:47Z"),
        ("A_Concept", "2016-01-04T10:31:47Z"),
        ("A_Accepted", "2016-01-04T10:33:05Z"),
        ("A_Complete", "2016-01-09T10:20:03Z"),
        ("A_Validating", "2016-02-02T07:29:35Z"),
        ("A_Incomplete", "2016-02-02T08:11:21Z"),
        ("A_Validating", "2016-02-03T07:44:14Z"),
        ("A_Pending", "2016-02-03T14:07:44Z"),
    ))
    assert h.stages == ("created", "accepted", "offer_sent", "validating", "won")
    assert h.entries[3] == StageEntry("validating", "2016-02-02T07:29:35Z", "A_Validating")
    assert h.outcome == "won"


def test_lost_from_offer_sent_keeps_the_activity_as_the_reason():
    h = map_case(case(
        ("A_Create Application", "2016-01-02T20:55:17Z"),
        ("A_Submitted", "2016-01-02T20:55:17Z"),
        ("A_Concept", "2016-01-04T07:14:52Z"),
        ("A_Accepted", "2016-01-04T15:27:18Z"),
        ("A_Complete", "2016-01-04T15:32:14Z"),
        ("A_Cancelled", "2016-02-05T14:41:15Z"),
    ))
    # Submitted and Concept are part of created: no new stage, created keeps its first time
    assert h.entries[0] == StageEntry("created", "2016-01-02T20:55:17Z", "A_Create Application")
    assert h.stages == ("created", "accepted", "offer_sent", "lost")
    assert h.entries[-1].activity == "A_Cancelled"
    assert h.outcome == "lost"


def test_events_after_the_outcome_are_ignored_and_counted():
    # the full log has one case with A_Denied twice
    h = map_case(case(
        ("A_Create Application", "2016-03-01T09:00:00Z"),
        ("A_Accepted", "2016-03-01T10:00:00Z"),
        ("A_Denied", "2016-03-02T10:00:00Z"),
        ("A_Denied", "2016-03-02T10:05:00Z"),
    ))
    assert h.stages == ("created", "accepted", "lost")
    assert h.entries[-1].entered_at == "2016-03-02T10:00:00Z"
    assert h.ignored_after_outcome == 1


def test_a_case_without_outcome_is_open():
    h = map_case(case(("A_Create Application", "2016-12-28T14:13:27Z"),
                      ("A_Accepted", "2016-12-28T19:40:59Z"),
                      ("A_Complete", "2016-12-28T19:50:49Z")))
    assert h.outcome == "open"
    assert h.stages[-1] == "offer_sent"


def test_events_are_taken_in_sequence_order():
    events = case(("A_Create Application", "2016-01-01T08:00:00Z"),
                  ("A_Accepted", "2016-01-01T09:00:00Z"))
    assert map_case(reversed(events)).stages == ("created", "accepted")


def test_unknown_status_stops_the_run():
    with pytest.raises(ValueError, match="A_Shredded"):
        map_case(case(("A_Create Application", "2016-01-01T08:00:00Z"),
                      ("A_Shredded", "2016-01-02T08:00:00Z")))


def test_mixed_cases_are_refused():
    events = case(("A_Create Application", "2016-01-01T08:00:00Z"))
    events += case(("A_Accepted", "2016-01-01T09:00:00Z"), case_id="Application_2")
    with pytest.raises(ValueError, match="mixed"):
        map_case(events)


def test_fixture_cases():
    with open_log(HERE / "fixtures" / "tiny_log.xes") as f:
        cases = map_cases(e for trace in parse_xes(f) for e in trace)
    assert cases == [
        CaseHistory("Application_100", (StageEntry("created", "2016-01-04T08:00:00Z", "A_Create Application"),)),
        CaseHistory("Application_250", (StageEntry("won", "2016-02-03T12:00:00Z", "A_Pending"),)),
    ]
    assert [c.outcome for c in cases] == ["open", "won"]


@pytest.fixture(scope="module")
def sample_cases() -> list[CaseHistory]:
    return map_cases(load_events(SAMPLE))


def test_sample_stage_order(sample_cases):
    for c in sample_cases:
        stages = c.stages
        assert stages[0] == "created", c.case_id
        open_part = [s for s in stages if s not in OUTCOMES]
        assert [ORDER[s] for s in open_part] == sorted(set(ORDER[s] for s in open_part)), c.case_id
        # an outcome, if any, is the last entry and the only one
        assert all(s not in OUTCOMES for s in stages[:-1]), c.case_id
        times = [e.entered_at for e in c.entries]
        assert times == sorted(times), c.case_id
        assert c.ignored_after_outcome == 0


def test_sample_every_case_ends_won_lost_or_open(sample_cases):
    assert len(sample_cases) == 651
    assert {c.outcome for c in sample_cases} <= {"won", "lost", "open"}
    # 368 A_Pending, 207 A_Cancelled + 74 A_Denied, and the 2 cases whose last
    # event is A_Incomplete or A_Complete (both from late December 2016)
    assert outcome_counts(sample_cases) == {"won": 368, "lost": 281, "open": 2}
    assert Counter(c.entries[-1].activity for c in sample_cases if c.outcome == "lost") == \
        {"A_Cancelled": 207, "A_Denied": 74}


def test_sample_paths(sample_cases):
    paths = Counter(c.stages for c in sample_cases)
    assert paths == {
        ("created", "accepted", "offer_sent", "validating", "won"): 368,
        ("created", "accepted", "offer_sent", "lost"): 184,
        ("created", "accepted", "offer_sent", "validating", "lost"): 96,
        ("created", "accepted", "lost"): 1,
        ("created", "accepted", "offer_sent", "validating"): 1,
        ("created", "accepted", "offer_sent"): 1,
    }
    assert reached_counts(sample_cases) == {
        "created": 651, "accepted": 651, "offer_sent": 650, "validating": 465, "won": 368, "lost": 281,
    }


def test_a_hand_checked_sample_case(sample_cases):
    # Application_37839400, read off the first lines of bpi2017_sample.csv
    h = next(c for c in sample_cases if c.case_id == "Application_37839400")
    assert [(e.stage, e.entered_at) for e in h.entries] == [
        ("created", "2016-01-04T10:31:47Z"),
        ("accepted", "2016-01-04T10:33:05Z"),
        ("offer_sent", "2016-01-09T10:20:03Z"),
        ("validating", "2016-02-02T07:29:35Z"),
        ("won", "2016-02-03T14:07:44Z"),
    ]


def test_freezing_turns_later_outcomes_into_open_cases():
    events = load_events(SAMPLE)
    cutoff = "2016-06-30T23:59:59Z"
    frozen = map_cases(freeze_at(events, cutoff))
    full = {c.case_id: c for c in map_cases(events)}
    for c in frozen:
        assert all(e.entered_at <= cutoff for e in c.entries)
        later = full[c.case_id]
        # what was known at the cutoff is the start of what happened
        assert later.entries[:len(c.entries)] == c.entries
        if c.outcome == "open":
            assert later.outcome == "open" or later.entries[-1].entered_at > cutoff


# --- the same metric code on mapped cases --------------------------------------


def three_cases() -> list[CaseHistory]:
    """Three invented applications, small enough to work every metric by hand.

    A: created 1 Mar, accepted 1 Mar, offer sent 2 Mar, validating 12 Mar, won 14 Mar
    B: created 1 Mar, accepted 2 Mar, offer sent 3 Mar, cancelled 23 Mar
    C: created 5 Mar, accepted 5 Mar, offer sent 6 Mar, nothing since (open)
    """
    a = case(("A_Create Application", "2016-03-01T08:00:00Z"), ("A_Concept", "2016-03-01T08:00:00Z"),
             ("A_Accepted", "2016-03-01T15:00:00Z"), ("A_Complete", "2016-03-02T09:00:00Z"),
             ("A_Validating", "2016-03-12T09:00:00Z"), ("A_Incomplete", "2016-03-12T11:00:00Z"),
             ("A_Validating", "2016-03-13T09:00:00Z"), ("A_Pending", "2016-03-14T09:00:00Z"),
             case_id="Application_100")
    b = case(("A_Create Application", "2016-03-01T10:00:00Z"), ("A_Accepted", "2016-03-02T10:00:00Z"),
             ("A_Complete", "2016-03-03T10:00:00Z"), ("A_Cancelled", "2016-03-23T10:00:00Z"),
             case_id="Application_200")
    c = case(("A_Create Application", "2016-03-05T10:00:00Z"), ("A_Accepted", "2016-03-05T12:00:00Z"),
             ("A_Complete", "2016-03-06T10:00:00Z"), case_id="Application_300")
    return map_cases(a + b + c)


def test_naive_views_on_mapped_cases():
    conn = load_database(three_cases())
    conv = {(r["from_stage"], r["to_stage"]): r for r in metrics.conversion(conn)}
    assert list(conv) == [("created", "accepted"), ("accepted", "offer_sent"),
                          ("offer_sent", "validating"), ("validating", "won")]
    # all three got an offer; only A came back to be validated, C is still waiting
    step = conv[("offer_sent", "validating")]
    assert (step["entered"], step["moved_on"], step["still_in_stage"]) == (3, 1, 1)
    times = {r["stage"]: r for r in metrics.time_in_stage(conn)}
    # finished offer_sent stays: A 2 -> 12 Mar = 10 days, B 3 -> 23 Mar = 20 days; median 15
    assert times["offer_sent"]["finished_spells"] == 2
    assert times["offer_sent"]["median_days"] == 15
    assert times["offer_sent"]["still_open"] == 1
    # A's Incomplete/Validating loop is one validating stay: 12 -> 14 Mar
    assert times["validating"]["median_days"] == 2


def test_censoring_aware_metrics_on_mapped_cases():
    conn = load_database(three_cases())
    as_of = date(2016, 3, 26)
    km = {r["stage"]: r for r in censoring.km_time_in_stage(conn, as_of, BPI_TIMED)}
    # offer_sent: exits at 10 (A) and 20 (B), C censored at 20 (6 -> 26 Mar).
    # day 10: 3 at risk, 1 exit -> 2/3; day 20: 2 at risk (C still counts), 1 exit -> 1/3
    assert [(r["day"], r["at_risk"], r["exits"], r["censored"]) for r in km["offer_sent"]["table"]] == \
        [(10, 3, 1, 0), (20, 2, 1, 1)]
    assert km["offer_sent"]["km_median_days"] == 20
    conv = {r["from_stage"]: r for r in censoring.matured_conversion(conn, as_of, 14, BPI_LINE)}
    # all three offers sent by 12 Mar, so all matured; only A validated within 14 days
    assert (conv["offer_sent"]["matured"], conv["offer_sent"]["converted_in_window"]) == (3, 1)


def test_partner_database_still_uses_the_partner_line():
    conn = connect()
    assert [r["from_stage"] for r in metrics.conversion(conn)][0] == "identified"


def test_command_on_the_sample(capsys):
    assert main(["bpi-stages", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["outcomes"] == {"won": 368, "lost": 281, "open": 2}
    assert out["censoring_aware"]["as_of"] == "2017-01-29"
    conv = {r["from_stage"]: r for r in out["conversion"]}
    # 465 of the 650 applications that got an offer reached validating (fits the path counts above)
    assert (conv["offer_sent"]["entered"], conv["offer_sent"]["moved_on"]) == (650, 465)
    assert (conv["validating"]["entered"], conv["validating"]["moved_on"]) == (465, 368)
    assert out["offer_cancellations"] == {"cancelled_from_offer": 182, "most_common_days": 31,
                                         "with_that_gap": 139}


def test_offer_cancellations_by_hand():
    # A: offer 1 Mar 23:30, cancelled 1 Apr 00:10 -> 31 calendar days (the clock gap is 30 days 41 min)
    # B: offer 3 Mar, cancelled 3 Apr -> 31 days
    # C: offer 3 Mar, cancelled 7 Mar -> 4 days
    # D: offer 3 Mar, denied 10 Mar -> lost but not cancelled, left out
    # E: cancelled from accepted, before any offer -> left out
    # F: offer sent, still open -> left out
    # Cancelled from offer: A, B, C = 3; gaps 31, 31, 4, so the most common is 31 (2 cases).
    created = ("A_Create Application", "2016-02-20T09:00:00Z")
    accepted = ("A_Accepted", "2016-02-21T09:00:00Z")
    cases = [
        map_case(case(created, accepted, ("A_Complete", "2016-03-01T23:30:00Z"),
                      ("A_Cancelled", "2016-04-01T00:10:00Z"), case_id="Application_1")),
        map_case(case(created, accepted, ("A_Complete", "2016-03-03T10:00:00Z"),
                      ("A_Cancelled", "2016-04-03T10:00:00Z"), case_id="Application_2")),
        map_case(case(created, accepted, ("A_Complete", "2016-03-03T10:00:00Z"),
                      ("A_Cancelled", "2016-03-07T10:00:00Z"), case_id="Application_3")),
        map_case(case(created, accepted, ("A_Complete", "2016-03-03T10:00:00Z"),
                      ("A_Denied", "2016-03-10T10:00:00Z"), case_id="Application_4")),
        map_case(case(created, accepted, ("A_Cancelled", "2016-02-25T10:00:00Z"), case_id="Application_5")),
        map_case(case(created, accepted, ("A_Complete", "2016-03-03T10:00:00Z"), case_id="Application_6")),
    ]
    assert [c.stages[-2:] for c in cases[:3]] == [("offer_sent", "lost")] * 3
    assert offer_cancellations(cases) == {"cancelled_from_offer": 3, "most_common_days": 31,
                                          "with_that_gap": 2}
    # a tie goes to the shorter gap; no cancelled offers gives no gap
    assert offer_cancellations(cases[1:3])["most_common_days"] == 4
    assert offer_cancellations(cases[3:]) == {"cancelled_from_offer": 0, "most_common_days": None,
                                              "with_that_gap": 0}


FULL_LOG = HERE.parent / "data" / "raw" / "bpi2017_application_events.csv"


@pytest.mark.skipif(not FULL_LOG.exists(), reason="full log not downloaded (python scripts/fetch_bpi2017.py)")
def test_full_log_if_downloaded():
    cases = map_cases(load_events(FULL_LOG))
    assert outcome_counts(cases) == {"won": 17228, "lost": 14183, "open": 98}
    assert sum(c.ignored_after_outcome for c in cases) == 1   # one case denied twice
    # quoted in the README and docs/DATA.md: 7,124 of 9,307 cancelled exactly 31 days after the offer
    assert offer_cancellations(cases) == {"cancelled_from_offer": 9307, "most_common_days": 31,
                                          "with_that_gap": 7124}
    for c in cases:
        open_part = [ORDER[s] for s in c.stages if s not in OUTCOMES]
        assert open_part == sorted(set(open_part)) and open_part[0] == 0, c.case_id
        assert all(s not in OUTCOMES for s in c.stages[:-1]), c.case_id
