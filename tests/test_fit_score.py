"""Fit scores worked out by hand from the rule in fit_score.toml."""

from partner_followup.fit_score import load_rule, max_score, score

RULE = load_rule()


def _points(result):
    return {line.criterion: line.points for line in result.lines}


def test_best_possible_partner_scores_100():
    # accelerator 25 + audience>=5000 20 + warm 15 + programme 10 + Bay Area 10
    # + tags fintech 10 + students 5 + founders 5 + b2b 5 = 25, capped at 20 -> 100
    p = dict(category="accelerator", audience_size=5000, warm_intro=1, has_partner_program=1,
             region="Bay Area", tags=["fintech", "students", "founders", "b2b"])
    result = score(p, RULE)
    assert result.total == 100
    assert result.max_total == 100 == max_score(RULE)
    assert _points(result)["tags"] == 20
    assert "capped at 20" in [l for l in result.lines if l.criterion == "tags"][0].reason


def test_small_coworking_space():
    # coworking 15 + audience 999 -> band 200..999 = 5 + students 5 = 25
    p = dict(category="coworking", audience_size=999, warm_intro=0, has_partner_program=0,
             region="Austin", tags=["students"])
    result = score(p, RULE)
    assert _points(result) == {"category": 15, "audience": 5, "warm_intro": 0,
                               "partner_program": 0, "region": 0, "tags": 5}
    assert result.total == 25


def test_missing_audience_counts_zero_and_says_unknown():
    # media 10 + unknown audience 0 + warm 15 + New York 10 = 35
    p = dict(category="media", audience_size=None, warm_intro=1, has_partner_program=0,
             region="New York", tags=[])
    result = score(p, RULE)
    assert result.total == 35
    audience = [l for l in result.lines if l.criterion == "audience"][0]
    assert audience.points == 0 and "unknown" in audience.reason


def test_unlisted_category_and_tag_case():
    # 'bakery' is not listed -> other 0; audience exactly 1000 -> 12; 'Fintech' matches fintech 10
    p = dict(category="Bakery", audience_size=1000, warm_intro=0, has_partner_program=0,
             region="", tags=["Fintech", "coffee"])
    result = score(p, RULE)
    assert _points(result) == {"category": 0, "audience": 12, "warm_intro": 0,
                               "partner_program": 0, "region": 0, "tags": 10}
    assert result.total == 22


def test_audience_band_boundaries():
    def audience_points(n):
        return _points(score(dict(category="other", audience_size=n, tags=[]), RULE))["audience"]

    assert audience_points(199) == 0
    assert audience_points(200) == 5
    assert audience_points(4999) == 12
    assert audience_points(5000) == 20
    assert audience_points(0) == 0


def test_lines_always_add_up_to_total():
    p = dict(category="university_club", audience_size=350, warm_intro=1, has_partner_program=1,
             region="boston", tags=["b2b", "founders"])
    result = score(p, RULE)
    # 20 + 5 + 15 + 10 + 10 (region match ignores case) + 10 = 70
    assert result.total == 70 == sum(l.points for l in result.lines)
    assert len(result.lines) == 6


def test_custom_rule_file(tmp_path):
    path = tmp_path / "rule.toml"
    path.write_text(
        """
[category]
accelerator = 50
other = 0
[audience]
bands = [{ min = 10, points = 1 }]
[warm_intro]
points = 0
[partner_program]
points = 0
[region]
points = 0
target = []
[tags]
cap = 0
points = {}
"""
    )
    rule = load_rule(path)
    assert score(dict(category="accelerator", audience_size=10, tags=[]), rule).total == 51
