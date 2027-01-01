from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import batched

from pydantic import ValidationError

from info_pipeline.adapters.base import Adapter, ExtractContext, PermanentExtractError
from info_pipeline.address_points import AddressPoints
from info_pipeline.clock import japan_today, utcnow
from info_pipeline.db import ExistingEntity, LastRead, MissingCategoryError, Repository
from info_pipeline.dedupe import (
    PLACE_DISTANCE_METERS,
    SIMILARITY_THRESHOLD,
    match_venue,
    name_similarity,
    names_several_venues,
    place_duplicate,
)
from info_pipeline.event_categories import classify_event, for_children
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.reconcile import (
    Change,
    compare,
    needs_human,
    origin_label,
    review_reasons_for_new,
    snapshot,
    venue_unread,
)
from info_pipeline.records import EventRecord, PlaceRecord, Record
from info_pipeline.storage import RawStore, content_hash, storage_path

STALE_AFTER_MISSES = 2
ON_THE_SITE = ("published", "stale")
BATCH = 50
TOLERATED_ERRORS = 0.1


@dataclass
class RunSummary:
    source: str
    fetched: int = 0
    changed: int = 0
    records: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: int = 0
    skipped: bool = False
    messages: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.errors == 0:
            return "succeeded"
        return "partial" if self.records or self.fetched else "failed"

    @property
    def needs_attention(self) -> bool:
        if self.skipped:
            return False
        return self.fetched == 0 or self.errors > max(self.fetched, self.records) * TOLERATED_ERRORS


@dataclass(frozen=True)
class Target:
    id: str
    kind: str
    name: str
    address: str | None


@dataclass
class Runner:
    repo: Repository
    fetcher: PoliteFetcher
    store: RawStore
    today: Callable[[], date] = japan_today
    now: Callable[[], datetime] = utcnow
    force: bool = False

    def run(self, adapter: Adapter) -> RunSummary:
        spec = adapter.spec
        summary = RunSummary(source=spec.slug)
        source_id = self.repo.upsert_source(spec)
        if not self.repo.source_enabled(source_id):
            summary.skipped = True
            summary.messages.append("source is disabled")
            return summary
        job_id, _ = self.repo.start_job(source_id)
        started_at = self.now()
        if hasattr(adapter, "with_known_places"):
            adapter = adapter.with_known_places(self.repo.places_on_the_site(source_id))
        self.repo.commit()
        try:
            documents = adapter.fetch(self.fetcher)
        except Exception as error:
            summary.errors += 1
            self.repo.record_error(job_id, source_id, "fetch", repr(error))
            documents = []
        unread_pages: list[str] = []
        list_was_read = summary.errors == 0
        for failure in getattr(documents, "failures", []):
            summary.errors += 1
            if failure.one_page:
                unread_pages.append(failure.url)
            else:
                list_was_read = False
            self.repo.record_error(job_id, source_id, "fetch", failure.message, detail={"url": failure.url})
        summary.fetched = len(documents)
        skipped = []
        for document in documents:
            skipped_id = self._process_document(adapter, document, source_id, job_id, summary)
            if skipped_id:
                skipped.append(skipped_id)
            self.repo.commit()
        if skipped:
            self._check_skipped(source_id, job_id, skipped, summary)
            self.repo.commit()
        self.repo.restore_found_again(source_id, started_at, STALE_AFTER_MISSES, self.now())
        if summary.fetched and list_was_read and summary.errors == len(unread_pages):
            self._mark_missing(source_id, started_at, unread_pages)
        self.repo.finish_job(
            job_id,
            summary.status,
            {
                "fetched": summary.fetched,
                "changed": summary.changed,
                "records": summary.records,
                "errors": summary.errors,
            },
            "; ".join(summary.messages) or None,
        )
        self.repo.commit()
        return summary

    def _process_document(
        self, adapter: Adapter, document: FetchResult, source_id: str, job_id: str, summary: RunSummary
    ) -> str | None:
        spec = adapter.spec
        fetched_at = self.now()
        digest = content_hash(document.body)
        previous = self.repo.last_document(source_id, document.url)
        changed = previous is None or previous["retry"] or previous["content_hash"] != digest
        if previous is not None and previous["content_hash"] == digest:
            path = previous["storage_path"]
        else:
            path = storage_path(spec.slug, fetched_at, digest, document.content_type)
            try:
                self.store.put(path, document.body, document.content_type)
            except Exception as error:
                summary.errors += 1
                self.repo.record_error(job_id, source_id, "store", repr(error))
                return None
        document_id = self.repo.insert_document(
            source_id, job_id, document.url, document.status, document.content_type, digest, path, changed, fetched_at
        )
        if not changed and not self.force:
            assert previous is not None
            self.repo.carry_seen(source_id, str(previous["id"]), document_id, self.now())
            return document_id
        summary.changed += 1
        try:
            records = adapter.extract(document, ExtractContext(today=self.today()))
        except ValidationError as error:
            summary.errors += 1
            self.repo.record_error(
                job_id,
                source_id,
                "validate",
                "record failed schema validation",
                document_id,
                {"errors": error.errors(include_url=False, include_context=False)},
            )
            return None
        except Exception as error:
            summary.errors += 1
            retry = not isinstance(error, PermanentExtractError)
            self.repo.record_error(job_id, source_id, "extract", repr(error), document_id, {"retry": retry})
            return None
        for group in batched(records, BATCH, strict=False):
            self._apply_group(group, source_id, document_id, job_id, spec.open_data, summary)
        return None

    def _apply_group(
        self,
        records: Sequence[Record],
        source_id: str,
        document_id: str,
        job_id: str,
        open_data: bool,
        summary: RunSummary,
    ) -> None:
        if len({record.external_key for record in records}) < len(records):
            for record in records:
                self._apply_group([record], source_id, document_id, job_id, open_data, summary)
            return
        try:
            counted = self._apply_together(records, source_id, document_id, job_id, open_data)
        except Exception as error:
            if len(records) > 1:
                for record in records:
                    self._apply_group([record], source_id, document_id, job_id, open_data, summary)
                return
            summary.records += 1
            summary.errors += 1
            retry = isinstance(error, MissingCategoryError)
            detail = {"external_key": records[0].external_key, "retry": retry}
            self.repo.record_error(job_id, source_id, "reconcile", repr(error), document_id, detail)
            return
        summary.records += len(records)
        summary.created += counted.created
        summary.updated += counted.updated
        summary.unchanged += counted.unchanged

    def _apply_together(
        self, records: Sequence[Record], source_id: str, document_id: str, job_id: str, open_data: bool
    ) -> RunSummary:
        counted = RunSummary(source=source_id)
        with self.repo.batch():
            known = self.repo.find_by_sources(source_id, [record.external_key for record in records])
            created: list[Target] = []
            for record in records:
                existing = known.get(record.external_key)
                entity_id = self.apply_record(record, existing, source_id, document_id, job_id, open_data, counted)
                if existing is None:
                    address = record.address if isinstance(record, PlaceRecord) else None
                    created.append(Target(entity_id, record.kind, record.name, address))
            check_duplicates(self.repo, created)
        return counted

    def _check_skipped(self, source_id: str, job_id: str, document_ids: list[str], summary: RunSummary) -> None:
        try:
            with self.repo.conn.transaction():
                reads = self.repo.last_reads(source_id, document_ids)
                fetched = {read.entity.id for read in reads}
                unchecked = {read.entity.id for read in reads if not self._still_agrees(read)}
                self.repo.touch_skipped(sorted(fetched), sorted(fetched - unchecked), self.now())
        except Exception as error:
            summary.errors += 1
            self.repo.record_error(job_id, source_id, "reconcile", repr(error))

    def _still_agrees(self, read: LastRead) -> bool:
        entity = read.entity
        if read.output is None or entity.status not in ON_THE_SITE:
            return False
        try:
            record = (EventRecord if entity.kind == "event" else PlaceRecord).model_validate(read.output)
        except ValidationError:
            return False
        if record.verified_at is not None:
            return False
        found = compare(record, entity.snapshot, entity.field_origins, self.today())
        return found.plan.unchanged and found.checked

    def apply_record(
        self,
        record: Record,
        existing: ExistingEntity | None,
        source_id: str,
        document_id: str,
        job_id: str,
        open_data: bool,
        summary: RunSummary,
    ) -> str:
        now = self.now()
        checked_at = record.verified_at
        origin = origin_label(open_data)

        extraction_id = self.repo.insert_extraction(document_id, job_id, record)
        if existing is None:
            reasons = review_reasons_for_new(record, open_data)
            status = "pending_review" if needs_human(reasons) else "published"
            verification = "open_data" if open_data else "rule_extracted"
            entity_id = self.repo.create_entity(
                record, source_id, document_id, extraction_id, status, verification, origin, now, checked_at
            )
            created = snapshot(record)
            self.repo.add_revision(
                entity_id,
                origin,
                "created",
                [_change(name, None, value) for name, value in created.items() if value not in (None, [], {})],
                extraction_id,
            )
            for reason in reasons:
                detail = {"missing": record.missing_required()} if reason == "missing_required" else {}
                self.repo.open_review(entity_id, reason, extraction_id, detail)
            self._link_venue(entity_id, record)
            summary.created += 1
            return entity_id
        found = compare(record, existing.snapshot, existing.field_origins, self.today())
        plan = found.plan
        corrected = [change.field for change in plan.human_conflicts if change.field in ("venue_name", "address")]
        unread = ["venue_name"] if venue_unread(record) else []
        kept = {name: existing.snapshot[name] for name in [*unread, *corrected]}
        record = record.model_copy(update=kept)
        by_name_only = existing.field_origins.get("category_slug") == {"by": "rule"}
        if by_name_only and record.category_slug and record.category_slug == existing.snapshot["category_slug"]:
            existing.field_origins.update(self.repo.confirm_category(existing.id, origin, extraction_id))
        public = existing.status in ON_THE_SITE
        verified = public and found.checked
        if plan.unchanged:
            self.repo.touch_fetched(existing.id, verified=verified, now=now, verified_at=checked_at)
            summary.unchanged += 1
        else:
            if plan.updates:
                self.repo.update_entity(
                    existing.id,
                    record,
                    plan.updates,
                    existing.field_origins,
                    origin,
                    extraction_id,
                    verified=verified,
                    now=now,
                    verified_at=checked_at,
                )
                self.repo.add_revision(existing.id, origin, "source changed", plan.changes, extraction_id)
            else:
                self.repo.touch_fetched(existing.id, verified=False, now=now)
            if plan.important and public:
                self.repo.open_review(
                    existing.id,
                    "important_change",
                    extraction_id,
                    {
                        "fields": [c.field for c in plan.changes + plan.human_conflicts],
                        "human_conflicts": [c.field for c in plan.human_conflicts],
                    },
                )
            summary.updated += 1
        if isinstance(record, EventRecord):
            if "venue_name" in plan.updates:
                self.repo.unlink_event_place(existing.id)
            self._link_venue(existing.id, record)
        self.repo.mark_seen(source_id, record.external_key, document_id, now)
        return existing.id

    def _link_venue(self, entity_id: str, record: Record) -> None:
        if not isinstance(record, EventRecord):
            return
        place_id = match_venue(record.venue_name, self.repo.city_places(record.city_slug))
        if place_id:
            self.repo.link_event_place(entity_id, place_id)
        elif names_several_venues(record.venue_name):
            self.repo.unlink_event_place(entity_id)

    def _mark_missing(self, source_id: str, started_at: datetime, unread_pages: Sequence[str]) -> None:
        for row in self.repo.mark_missing(source_id, started_at, self.now(), unread_pages):
            if row["missed_count"] >= STALE_AFTER_MISSES:
                self.repo.mark_stale(str(row["entity_id"]), STALE_AFTER_MISSES)
        self.repo.commit()


def _change(name: str, before: object, after: object) -> Change:
    return Change(field=name, before=before, after=after)


def check_duplicates(repo: Repository, targets: Sequence[Target]) -> int:
    if not targets:
        return 0
    found = []
    neighbours = repo.duplicate_neighbours([(target.id, target.kind) for target in targets], PLACE_DISTANCE_METERS)
    for target, others in zip(targets, neighbours, strict=True):
        for other in others:
            score = name_similarity(target.name, other["name"])
            if target.kind == "event":
                matched = score >= SIMILARITY_THRESHOLD
            else:
                distance = other.get("distance")
                matched = place_duplicate(
                    target.name,
                    other["name"],
                    float(distance) if distance is not None else None,
                    (target.address, other.get("address")),
                )
            if matched:
                evidence = {"names": [target.name, other["name"]], "kind": target.kind}
                found.append((target.id, str(other["id"]), score, evidence))
    return repo.add_duplicate_candidates(found)


def scan_duplicates(repo: Repository, ids: list[str] | None = None) -> int:
    added = 0
    targets = [Target(str(row["id"]), row["kind"], row["name"], row["address"]) for row in repo.dedupe_targets(ids)]
    for group in batched(targets, BATCH, strict=False):
        added += check_duplicates(repo, group)
    repo.commit()
    return added


ENDED_EVENT_DAYS = timedelta(days=30)
UNCHANGED_READS_KEPT = timedelta(days=30)
LATE_START = timedelta(hours=12)


def is_due(repo: Repository, adapter: Adapter, now: datetime) -> bool:
    last = repo.last_complete_job(adapter.spec.slug)
    return last is None or now - last >= adapter.spec.fetch_interval - LATE_START


def prune_documents(repo: Repository, now: datetime) -> int:
    pruned = repo.prune_documents(now - UNCHANGED_READS_KEPT)
    repo.commit()
    return pruned


def expire_events(repo: Repository, today: date, now: datetime) -> tuple[int, int]:
    shown_since = today - ENDED_EVENT_DAYS
    restored = repo.restore_rescheduled_events(shown_since, now)
    archived = repo.archive_ended_events(shown_since, now)
    repo.commit()
    return archived, restored


def link_venues(repo: Repository) -> int:
    places: dict[str | None, list[tuple[str, str]]] = {}
    changed = 0
    for event in repo.events_to_link():
        city = event["city_slug"]
        if city not in places:
            places[city] = repo.city_places(city)
        linked = str(event["place_id"]) if event["place_id"] else None
        still_named = match_venue(event["venue_name"], [place for place in places[city] if place[0] == linked])
        place_id = match_venue(event["venue_name"], places[city]) or still_named
        if place_id == linked:
            continue
        if linked:
            repo.unlink_event_place(str(event["id"]))
        if place_id:
            repo.link_event_place(str(event["id"]), place_id)
        changed += 1
    repo.commit()
    return changed


def locate_places(repo: Repository, points: AddressPoints) -> int:
    located = 0
    for place in repo.places_to_locate():
        found = points.locate(place["address"])
        point = (round(found[0], 6), round(found[1], 6)) if found else None
        current = None if place["latitude"] is None else (round(place["latitude"], 6), round(place["longitude"], 6))
        if point != current and (point or points.covers(place["address"])):
            repo.set_derived_location(place, point)
            located += 1
    repo.commit()
    return located


def classify_events(repo: Repository) -> int:
    classified = 0
    for event in repo.events_to_classify():
        slug = classify_event(event["name"], event["audiences"])
        reason = "classified by audience" if for_children(event["audiences"]) else "classified by name"
        unsupported = slug is None and event["slug"] == "kids"
        if (
            (slug or unsupported)
            and slug != event["slug"]
            and repo.set_event_category(str(event["id"]), slug, event["slug"], reason)
        ):
            classified += 1
    repo.commit()
    return classified
