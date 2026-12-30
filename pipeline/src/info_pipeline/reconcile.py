from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from info_pipeline.records import EventRecord, Record

ENTITY_FIELDS = ("name", "summary", "city_slug", "category_slug")
PLACE_FIELDS = (
    "address",
    "latitude",
    "longitude",
    "hours_text",
    "closed_days_text",
    "is_free",
    "fee_text",
    "reservation_text",
    "conditions_text",
    "access_text",
    "official_url",
    "amenities",
)
EVENT_FIELDS = (
    "occurrences",
    "event_status",
    "venue_name",
    "address",
    "latitude",
    "longitude",
    "is_free",
    "fee_text",
    "audiences",
    "official_url",
    "application_url",
)
NO_OPINION_WHEN_NONE = frozenset({"summary", "category_slug"})
IMPORTANT_FIELDS = frozenset(
    {"occurrences", "event_status", "venue_name", "address", "latitude", "longitude", "is_free", "fee_text"}
)


def comparable_fields(record: Record) -> tuple[str, ...]:
    if isinstance(record, EventRecord):
        return ENTITY_FIELDS + EVENT_FIELDS
    return ENTITY_FIELDS + PLACE_FIELDS


PAGE_READ = "page_read"
PAGE_UNREAD = "page_unread"
HOURS_UNREAD = "hours_unread"
PAGE_FIELDS = frozenset({"fee_text", "is_free", "audiences", "category_slug"})


def venue_unread(record: Record) -> bool:
    return PAGE_UNREAD in record.flags and isinstance(record, EventRecord) and record.venue_name is None


def stated(record: Record) -> dict[str, Any]:
    incoming = snapshot(record)
    if PAGE_UNREAD in record.flags:
        return {
            name: value
            for name, value in incoming.items()
            if name not in PAGE_FIELDS and not (name in ("official_url", "venue_name") and value is None)
        }
    return incoming


def snapshot(record: Record) -> dict[str, Any]:
    data = record.model_dump(mode="json")
    return {name: data.get(name) for name in comparable_fields(record)}


@dataclass(frozen=True)
class Change:
    field: str
    before: Any
    after: Any


@dataclass
class Plan:
    updates: dict[str, Any] = field(default_factory=dict)
    changes: list[Change] = field(default_factory=list)
    human_conflicts: list[Change] = field(default_factory=list)

    @property
    def unchanged(self) -> bool:
        return not self.changes and not self.human_conflicts

    @property
    def important(self) -> bool:
        return any(change.field in IMPORTANT_FIELDS for change in self.changes) or bool(self.human_conflicts)


def plan_update(current: Mapping[str, Any], incoming: Mapping[str, Any], origins: Mapping[str, Any]) -> Plan:
    plan = Plan()
    for name, after in incoming.items():
        before = current.get(name)
        if before == after or (name in NO_OPINION_WHEN_NONE and after is None) or (name == "audiences" and after == []):
            continue
        change = Change(field=name, before=before, after=after)
        if (origins.get(name) or {}).get("by") == "human":
            plan.human_conflicts.append(change)
            continue
        plan.updates[name] = after
        plan.changes.append(change)
    return plan


def withdrawn(record: Record, current: Mapping[str, Any], origins: Mapping[str, Any]) -> list[Change]:
    if PAGE_READ not in record.flags:
        return []
    incoming = snapshot(record)
    return [
        Change(field=name, before=current[name], after=incoming[name])
        for name in ("audiences", "category_slug")
        if current.get(name) and not incoming[name] and _set_by_a_source(origins.get(name) or {})
    ]


def _set_by_a_source(origin: Mapping[str, Any]) -> bool:
    return origin.get("by") in ("rule", "open_data") and bool(origin.get("extraction_id"))


def _withhold(plan: Plan, field_name: str) -> None:
    plan.updates.pop(field_name, None)
    plan.changes = [change for change in plan.changes if change.field != field_name]
    plan.human_conflicts = [change for change in plan.human_conflicts if change.field != field_name]


@dataclass(frozen=True)
class Comparison:
    plan: Plan
    unread: bool
    outlived: list[str]

    @property
    def checked(self) -> bool:
        return not (self.plan.human_conflicts or self.unread or self.outlived)


def _shows_what_the_page_said(record: Record, current: Mapping[str, Any], origins: Mapping[str, Any]) -> bool:
    if PAGE_UNREAD not in record.flags:
        return False
    incoming = snapshot(record)
    not_stated = {name for name in ("official_url", "venue_name") if incoming.get(name) is None}
    named_only = {"category_slug"} if not (origins.get("category_slug") or {}).get("extraction_id") else set()
    return any(current.get(name) not in (None, []) for name in (PAGE_FIELDS | not_stated) - named_only)


def _ahead(sessions: Sequence[Mapping[str, Any]] | None, today: date) -> list[Mapping[str, Any]]:
    return [session for session in sessions or () if session["ends_on"] >= today.isoformat()]


def _without_the_hours_of(record: Record, current: Mapping[str, Any], today: date) -> bool:
    def days(sessions: Sequence[Mapping[str, Any]]) -> set[tuple[Any, Any]]:
        return {(session["starts_on"], session["ends_on"]) for session in sessions}

    ours, theirs = _ahead(current.get("occurrences"), today), _ahead(snapshot(record).get("occurrences"), today)
    lost = any(session["start_time"] for session in ours) and not any(session["start_time"] for session in theirs)
    return HOURS_UNREAD in record.flags and lost and days(ours) == days(theirs)


def compare(record: Record, current: Mapping[str, Any], origins: Mapping[str, Any], today: date) -> Comparison:
    said = stated(record)
    sessions = _ahead(said.get("occurrences"), today)
    if sessions and sessions == _ahead(current.get("occurrences"), today):
        said = {name: value for name, value in said.items() if name != "occurrences"}
    plan = plan_update(current, said, origins)
    for change in withdrawn(record, current, origins):
        plan.updates[change.field] = change.after
        plan.changes.append(change)
    hours_unread = _without_the_hours_of(record, current, today)
    if hours_unread:
        _withhold(plan, "occurrences")
    incoming = snapshot(record)
    return Comparison(
        plan=plan,
        unread=hours_unread or _shows_what_the_page_said(record, current, origins),
        outlived=[
            name
            for name in ("summary", "category_slug", "audiences")
            if current.get(name)
            and not incoming.get(name)
            and name not in plan.updates
            and (origins.get(name) or {}).get("extraction_id")
        ],
    )


AUTO_APPROVED_REASONS = frozenset({"new", "stale", "important_change"})


def needs_human(reasons: Sequence[str]) -> bool:
    return any(reason not in AUTO_APPROVED_REASONS for reason in reasons)


def review_reasons_for_new(record: Record, open_data: bool) -> list[str]:
    reasons: list[str] = []
    if record.missing_required():
        reasons.append("missing_required")
    if not open_data:
        reasons.append("new")
    return reasons


def origin_label(open_data: bool) -> str:
    return "open_data" if open_data else "rule"
