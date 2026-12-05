"""The segment rule on its own, without a database."""

import pytest

from partner_followup.segments import BadFilter, Segment

QUARRY = dict(tags=["b2b", "fintech"], stage="contacted", fit_score=72, owner="jr")


def test_empty_segment_keeps_everything():
    assert Segment.build().matches(**QUARRY)
    assert Segment.build().matches(tags=[], stage=None, fit_score=0, owner=None)


def test_every_condition_must_hold():
    assert Segment.build(tags=["FINTECH"], stage="Contacted", min_fit=72, owner=" JR ").matches(**QUARRY)
    assert not Segment.build(tags=["fintech"], min_fit=73).matches(**QUARRY)
    assert not Segment.build(tags=["fintech", "founders"]).matches(**QUARRY)
    assert not Segment.build(stage="responded").matches(**QUARRY)
    assert not Segment.build(owner="kb").matches(**QUARRY)


def test_partner_without_stage_or_owner():
    bare = dict(tags=[], stage=None, fit_score=55, owner=None)
    assert not Segment.build(stage="identified").matches(**bare)
    assert not Segment.build(owner="kb").matches(**bare)
    assert Segment.build(min_fit=55).matches(**bare)


@pytest.mark.parametrize("kwargs", [{"tags": [""]}, {"stage": "closed"}, {"min_fit": -1}, {"owner": "  "}])
def test_bad_values_raise(kwargs):
    with pytest.raises(BadFilter):
        Segment.build(**kwargs)
