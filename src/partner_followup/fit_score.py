"""Partner fit score: a points rule read from fit_score.toml.

The score is a plain sum. Every criterion produces one line saying how many
points it gave and why, so anyone can check the total by adding the lines.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class ScoreLine:
    criterion: str
    points: int
    reason: str


@dataclass(frozen=True)
class FitScore:
    total: int
    max_total: int
    lines: tuple[ScoreLine, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "max_total": self.max_total,
            "lines": [line.__dict__ for line in self.lines],
        }


def load_rule(path: str | Path | None = None) -> dict[str, Any]:
    """Read the rule file; by default the one shipped with the package."""
    if path is None:
        text = resources.files("partner_followup").joinpath("fit_score.toml").read_text()
    else:
        text = Path(path).read_text()
    rule = tomllib.loads(text)
    rule["audience"]["bands"] = sorted(rule["audience"]["bands"], key=lambda b: -b["min"])
    return rule


def max_score(rule: Mapping[str, Any]) -> int:
    return (
        max(rule["category"].values())
        + max(b["points"] for b in rule["audience"]["bands"])
        + rule["warm_intro"]["points"]
        + rule["partner_program"]["points"]
        + rule["region"]["points"]
        + rule["tags"]["cap"]
    )


def score(partner: Mapping[str, Any], rule: Mapping[str, Any] | None = None) -> FitScore:
    """Score one partner.

    `partner` needs the keys category, audience_size (int or None),
    warm_intro, has_partner_program (truthy/falsy), region and tags (list).
    """
    rule = rule or load_rule()
    lines = [
        _category_line(partner, rule),
        _audience_line(partner, rule),
        _flag_line("warm_intro", partner.get("warm_intro"), rule["warm_intro"]["points"],
                   "warm introduction available", "no warm introduction"),
        _flag_line("partner_program", partner.get("has_partner_program"), rule["partner_program"]["points"],
                   "runs a partner programme", "no partner programme"),
        _region_line(partner, rule),
        _tags_line(partner, rule),
    ]
    return FitScore(sum(l.points for l in lines), max_score(rule), tuple(lines))


def _category_line(partner, rule) -> ScoreLine:
    table = rule["category"]
    category = (partner.get("category") or "").strip().lower()
    if category in table and category != "other":
        return ScoreLine("category", table[category], f"category is {category}")
    return ScoreLine("category", table.get("other", 0), f"category '{category or 'blank'}' counts as other")


def _audience_line(partner, rule) -> ScoreLine:
    size = partner.get("audience_size")
    if size is None:
        return ScoreLine("audience", 0, "audience size unknown")
    for band in rule["audience"]["bands"]:
        if size >= band["min"]:
            return ScoreLine("audience", band["points"], f"audience {size} is at least {band['min']}")
    lowest = rule["audience"]["bands"][-1]["min"]
    return ScoreLine("audience", 0, f"audience {size} is below {lowest}")


def _flag_line(criterion, value, points, yes_text, no_text) -> ScoreLine:
    if value:
        return ScoreLine(criterion, points, yes_text)
    return ScoreLine(criterion, 0, no_text)


def _region_line(partner, rule) -> ScoreLine:
    region = (partner.get("region") or "").strip()
    targets = {t.lower() for t in rule["region"]["target"]}
    if region.lower() in targets:
        return ScoreLine("region", rule["region"]["points"], f"region {region} is a target region")
    return ScoreLine("region", 0, f"region '{region or 'blank'}' is not a target region")


def _tags_line(partner, rule) -> ScoreLine:
    table = rule["tags"]["points"]
    tags = sorted({t.strip().lower() for t in partner.get("tags") or [] if t.strip()})
    matched = [t for t in tags if t in table]
    raw = sum(table[t] for t in matched)
    capped = min(raw, rule["tags"]["cap"])
    if not matched:
        return ScoreLine("tags", 0, "no scoring tags")
    reason = "tags " + ", ".join(f"{t} (+{table[t]})" for t in matched)
    if capped < raw:
        reason += f" = {raw}, capped at {capped}"
    return ScoreLine("tags", capped, reason)
