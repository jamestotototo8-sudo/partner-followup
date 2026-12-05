"""Segment filters: pick out the partners an associate is working on today.

A filter holds up to four conditions: tags, stage, minimum fit score and
owner. A partner is kept only if it meets every condition that is set
(AND). Listing several tags means the partner must carry all of them, so
`fintech` and `founders` together give the partners tagged with both.

Tags and owners are compared without regard to upper or lower case or
surrounding spaces: `FinTech`, ` fintech ` and `fintech` are the same tag.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .pipeline import STAGES


class BadFilter(ValueError):
    """Raised when a filter value cannot match anything by construction."""


def normalise(value: str) -> str:
    return value.strip().lower()


@dataclass(frozen=True)
class Segment:
    tags: frozenset[str] = frozenset()
    stage: str | None = None
    min_fit: int | None = None
    owner: str | None = None

    @classmethod
    def build(cls, tags: Iterable[str] = (), stage: str | None = None,
              min_fit: int | None = None, owner: str | None = None) -> "Segment":
        clean_tags = set()
        for tag in tags:
            if not tag.strip():
                raise BadFilter("tag must not be blank")
            clean_tags.add(normalise(tag))
        if stage is not None:
            stage = normalise(stage)
            if stage not in STAGES:
                raise BadFilter(f"stage '{stage}' is not one of {', '.join(STAGES)}")
        if min_fit is not None and min_fit < 0:
            raise BadFilter(f"min_fit {min_fit} is negative")
        if owner is not None:
            if not owner.strip():
                raise BadFilter("owner must not be blank")
            owner = normalise(owner)
        return cls(frozenset(clean_tags), stage, min_fit, owner)

    def matches(self, *, tags: Iterable[str], stage: str | None, fit_score: int, owner: str | None) -> bool:
        if self.tags and not self.tags <= {normalise(t) for t in tags}:
            return False
        if self.stage is not None and stage != self.stage:
            return False
        if self.min_fit is not None and fit_score < self.min_fit:
            return False
        if self.owner is not None and normalise(owner or "") != self.owner:
            return False
        return True
