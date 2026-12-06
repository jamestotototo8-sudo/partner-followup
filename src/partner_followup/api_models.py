"""Request and response models for the HTTP API.

They exist so the /docs page shows the real field names and worked examples,
and so a request body is checked before any route code runs. The examples are
taken from the invented demo data (python -m partner_followup seed, GET calls
on 2026-12-04). Every check on a new partner or contact calls the same
function the CSV importer uses, so the API accepts and refuses exactly what a
sheet row would, with the same message. The routes are in api.py.
"""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .importer import (CHANNELS, DIRECTIONS, RowError, clean_audience, clean_channel, clean_date,
                       clean_direction, clean_domain, clean_flag, clean_tags, clean_text)


# Response models, with examples from the seeded demo data.

KESTREL_FIT_LINES = [
    {"criterion": "category", "points": 25, "reason": "category is accelerator"},
    {"criterion": "audience", "points": 5, "reason": "audience 700 is at least 200"},
    {"criterion": "warm_intro", "points": 15, "reason": "warm introduction available"},
    {"criterion": "partner_program", "points": 0, "reason": "no partner programme"},
    {"criterion": "region", "points": 0, "reason": "region 'Denver' is not a target region"},
    {"criterion": "tags", "points": 5, "reason": "tags founders (+5)"},
]
KESTREL_HISTORY = [
    {"stage": "identified", "entered_on": "2026-11-02", "reason": None},
    {"stage": "researched", "entered_on": "2026-11-03", "reason": None},
    {"stage": "contacted", "entered_on": "2026-11-04", "reason": None},
]


# POST /partners/10/followup/snooze on the seeded demo data.
TASK_EXAMPLE = {
    "id": 1, "partner_id": 10, "action": "snoozed", "acted_on": "2026-12-04", "due_on": "2026-11-18",
    "snooze_until": "2026-12-12", "back_on": "2026-12-14", "note": "their board meets on 10 December"}


class FitLine(BaseModel):
    criterion: str = Field(description="One criterion of the rule in fit_score.toml.")
    points: int
    reason: str


class FitBreakdown(BaseModel):
    total: int = Field(description="Sum of the points on the lines.")
    max_total: int = Field(description="Best possible score under the current rule.")
    lines: list[FitLine]


class StageEvent(BaseModel):
    stage: str
    entered_on: date
    reason: str | None = Field(description="Written reason; present for lost and parked.")


class Contact(BaseModel):
    id: int
    contacted_on: date
    channel: str
    direction: str = Field(description="out: we contacted them; in: they contacted us.")
    summary: str


class PartnerSummary(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 10, "name": "Kestrel Launch Lab", "category": "accelerator",
        "tags": ["founders"], "stage": "contacted", "fit_score": 50}]})

    id: int
    name: str
    category: str
    tags: list[str]
    stage: str | None = Field(description="Current stage; null if no stage has been recorded yet.")
    fit_score: int


class PartnerDetail(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 10, "name": "Kestrel Launch Lab", "domain": "kestrel-launch.example",
        "category": "accelerator", "region": "Denver", "audience_size": 700,
        "has_partner_program": False, "warm_intro": True, "owner": "kb",
        "created_on": "2026-11-02", "tags": ["founders"],
        "fit": {"total": 50, "max_total": 100, "lines": KESTREL_FIT_LINES},
        "stage": "contacted", "history": KESTREL_HISTORY,
        "contacts": [
            {"id": 22, "contacted_on": "2026-11-04", "channel": "email", "direction": "out",
             "summary": "first outreach"},
            {"id": 23, "contacted_on": "2026-11-11", "channel": "linkedin", "direction": "out",
             "summary": "follow-up 1"},
        ]}]})

    id: int
    name: str
    domain: str
    category: str
    region: str | None
    audience_size: int | None = Field(description="null means unknown.")
    has_partner_program: bool
    warm_intro: bool
    owner: str | None
    created_on: date
    tags: list[str]
    fit: FitBreakdown
    stage: str | None
    history: list[StageEvent]
    contacts: list[Contact]


class StageMove(BaseModel):
    stage: str = Field(examples=["researched"])
    on: date = Field(examples=["2026-12-04"])
    reason: str | None = Field(default=None, examples=[None],
                               description="Required when moving to lost or parked.")


class StageMoveResult(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 11, "stage": "researched", "history": [
            {"stage": "identified", "entered_on": "2026-11-09", "reason": None},
            {"stage": "researched", "entered_on": "2026-12-04", "reason": None}]}]})

    id: int
    stage: str | None
    history: list[StageEvent]


class FollowUpItem(BaseModel):
    partner_id: int
    name: str
    stage: str
    stage_since: date
    fit_score: int
    fit_lines: list[FitLine]
    last_contact: date | None
    days_since_last_contact: int | None = Field(description="Calendar days, weekends included.")
    due_on: date
    business_days_overdue: int = Field(description="Business days after due_on up to as_of; "
                                                   "weekends and holidays not counted.")
    reason: str
    snoozed_until: date | None = Field(default=None, description="Set when the item is back from a snooze; "
                                                                 "due_on is then the day it came back.")


class FollowUpQueue(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "as_of": "2026-12-04", "count": 8, "items": [{
            "partner_id": 10, "name": "Kestrel Launch Lab", "stage": "contacted",
            "stage_since": "2026-11-04", "fit_score": 50, "fit_lines": KESTREL_FIT_LINES,
            "last_contact": "2026-11-11", "days_since_last_contact": 23, "due_on": "2026-11-18",
            "business_days_overdue": 11,
            "reason": "no reply yet; send a follow-up: last contact 2026-11-11 (out, linkedin), "
                      "wait is 5 business days", "snoozed_until": None}]}]})

    as_of: date
    count: int
    items: list[FollowUpItem]


class NaiveStep(BaseModel):
    entered: int = Field(description="Partners who ever entered the first stage.")
    moved_on: int = Field(description="Of those, partners who ever entered the second stage.")
    still_in_stage: int = Field(description="Partners whose latest stage is the first one; "
                                            "the naive rate counts them as not converted.")
    conversion: float | None = Field(description="moved_on / entered; null if nobody entered.")


class MaturedStep(BaseModel):
    matured: int = Field(description="Partners who first entered the first stage at least "
                                     "window_days before as_of.")
    converted_in_window: int = Field(description="Of those, partners who entered the second "
                                                 "stage within window_days.")
    conversion: float | None = Field(description="converted_in_window / matured; null if none matured.")


class StepMetrics(BaseModel):
    from_stage: str
    to_stage: str
    naive: NaiveStep
    censoring_aware: MaturedStep


class NaiveTime(BaseModel):
    finished_stays: int
    open_stays: int = Field(description="Stays still in progress, left out of the naive median.")
    median_days: float | None
    mean_days: float | None


class KaplanMeierTime(BaseModel):
    stays: int = Field(description="Every stay entered by as_of, finished or not.")
    censored: int = Field(description="Stays still open on as_of: counted as 'at least this long'.")
    km_median_days: float | None = Field(description="Kaplan-Meier median; null if there are no "
                                                     "stays or survival never falls to one half.")


class StageTimeMetrics(BaseModel):
    stage: str
    naive: NaiveTime
    censoring_aware: KaplanMeierTime


class ResponseRate(BaseModel):
    contacted_partners: int
    responded_partners: int
    response_rate: float | None


class PipelineMetrics(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "as_of": "2026-12-04", "window_days": 30,
        "conversion": [{
            "from_stage": "contacted", "to_stage": "responded",
            "naive": {"entered": 9, "moved_on": 5, "still_in_stage": 3, "conversion": 5 / 9},
            "censoring_aware": {"matured": 6, "converted_in_window": 4, "conversion": 4 / 6}}],
        "time_in_stage": [{
            "stage": "contacted",
            "naive": {"finished_stays": 6, "open_stays": 3, "median_days": 6.0, "mean_days": 9.5},
            "censoring_aware": {"stays": 9, "censored": 3, "km_median_days": 11.0}}],
        "response_rate": {"contacted_partners": 9, "responded_partners": 6, "response_rate": 6 / 9}}]})

    as_of: date | None = Field(description="Date the censoring-aware figures are worked out for; "
                                            "null only when there is no stage history.")
    window_days: int
    conversion: list[StepMetrics]
    time_in_stage: list[StageTimeMetrics]
    response_rate: ResponseRate


class Problem(BaseModel):
    detail: str


# Request bodies for adding records. Each check calls the same function the
# CSV importer uses, so the API accepts and refuses exactly what a sheet row
# would, with the same message. Unknown fields are refused too, so a typo
# such as "warmintro" is reported instead of silently ignored.

def _date_or_text(value, column: str):
    return clean_date(value, column) if isinstance(value, str) else value


class NewPartner(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "name": "Juniper Robotics Club", "domain": "juniper-robotics.example",
        "category": "university_club", "region": "Boston", "audience_size": 450,
        "has_partner_program": False, "warm_intro": True, "owner": "kb",
        "created_on": "2026-12-04", "tags": ["students"]}]})

    name: str
    domain: str = Field(description="Web domain such as name.example; one partner per domain.")
    category: str = Field(description="For example accelerator, university_club, coworking, "
                                      "developer_community, media; anything else scores as other.")
    region: str | None = None
    audience_size: int | None = Field(default=None, description="Whole number of 0 or more; null if unknown.")
    has_partner_program: bool = False
    warm_intro: bool = False
    owner: str | None = None
    created_on: date = Field(default_factory=date.today, description="Defaults to today.")
    tags: list[str] = []

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_text(v, "name")

    @field_validator("category")
    @classmethod
    def _category(cls, v: str) -> str:
        return clean_text(v, "category").lower()

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str) -> str:
        return clean_domain(v)

    @field_validator("region", "owner")
    @classmethod
    def _optional_text(cls, v: str | None) -> str | None:
        return (v or "").strip() or None

    @field_validator("audience_size", mode="before")
    @classmethod
    def _audience(cls, v):
        return clean_audience(v)

    @field_validator("has_partner_program", "warm_intro", mode="before")
    @classmethod
    def _flags(cls, v, info):
        return bool(clean_flag(v, info.field_name)) if isinstance(v, str) else v

    @field_validator("created_on", mode="before")
    @classmethod
    def _created(cls, v):
        return _date_or_text(v, "created_on")

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return _check_tags(v)


def _check_tags(values: list[str]) -> list[str]:
    for tag in values:
        if ";" in tag:
            raise RowError(f"tag '{tag}' contains ';', which separates tags in the CSV format")
    return clean_tags(values)


class NewTags(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"tags": ["Fintech"]}]})

    tags: list[str] = Field(min_length=1, description="Tags to add; stored in lower case. "
                                                      "A tag the partner already has is left as it is.")

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        cleaned = _check_tags(v)
        if not cleaned:
            raise ValueError("give at least one tag that is not blank")
        return cleaned


class NewContact(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "contacted_on": "2026-12-04", "channel": "email", "direction": "in",
        "summary": "replied; asked for a call next week"}]})

    contacted_on: date
    channel: str = Field(json_schema_extra={"enum": list(CHANNELS)})
    direction: str = Field(json_schema_extra={"enum": list(DIRECTIONS)},
                           description="out: we contacted them; in: they contacted us.")
    summary: str = ""

    @field_validator("contacted_on", mode="before")
    @classmethod
    def _contacted(cls, v):
        return _date_or_text(v, "contacted_on")

    @field_validator("channel")
    @classmethod
    def _channel(cls, v: str) -> str:
        return clean_channel(v)

    @field_validator("direction")
    @classmethod
    def _direction(cls, v: str) -> str:
        return clean_direction(v)

    @field_validator("summary")
    @classmethod
    def _summary(cls, v: str) -> str:
        return v.strip()


class LoggedContact(Contact):
    partner_id: int


class MarkDone(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "on": "2026-12-04", "note": "sent the case study by email"}]})

    on: date = Field(description="Day the follow-up was dealt with; the partner must be in the queue that day.")
    note: str = ""

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        return v.strip()


class Snooze(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "on": "2026-12-04", "until": "2026-12-12", "note": "their board meets on 10 December"}]})

    on: date = Field(description="Day the item is snoozed; the partner must be in the queue that day.")
    until: date = Field(description="Day to bring it back; a weekend or holiday moves it to the next business day.")
    note: str = Field(description="Why it can wait; required.")

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a snooze needs a note saying why")
        return v.strip()

    @model_validator(mode="after")
    def _later(self):
        if self.until <= self.on:
            raise ValueError(f"until {self.until} must be after on {self.on}")
        return self


class TaskAction(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [TASK_EXAMPLE]})

    id: int
    partner_id: int
    action: str = Field(description="done or snoozed.")
    acted_on: date
    due_on: date = Field(description="Due date of the queue item when the action was taken.")
    snooze_until: date | None
    back_on: date | None = Field(description="First business day on or after snooze_until: "
                                             "the day the item returns to the queue.")
    note: str


# Path parameter of GET /export/{file}.
class ExportFile(str, Enum):
    partners = "partners.csv"
    stages = "stages.csv"
    contacts = "contacts.csv"
