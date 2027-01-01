from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta

import psycopg
import pytest
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from info_pipeline.adapters.base import (
    ExtractContext,
    FetchedDocuments,
    FetchFailure,
    PermanentExtractError,
    SourceSpec,
)
from info_pipeline.db import JST, Repository
from info_pipeline.http import FetchResult
from info_pipeline.records import EventRecord, Occurrence, PlaceRecord, Record
from info_pipeline.runner import (
    Runner,
    classify_events,
    expire_events,
    is_due,
    link_venues,
    locate_places,
    prune_documents,
    scan_duplicates,
)
from info_pipeline.storage import MemoryStore
from tests.local_db import connect_or_skip

pytestmark = pytest.mark.db


class RolledBackRepository(Repository):
    def commit(self) -> None:
        pass


def set_aside_events_already_in_the_database(conn) -> None:
    conn.execute(
        "update public.entities set status = 'archived' where kind = 'event' and status in ('published', 'stale')"
    )


@pytest.fixture
def repo():
    conn = connect_or_skip()
    try:
        set_aside_events_already_in_the_database(conn)
        yield RolledBackRepository(conn)
    finally:
        conn.rollback()
        conn.close()


def spec(slug: str, open_data: bool, **overrides) -> SourceSpec:
    base = SourceSpec(
        slug=slug,
        name=slug,
        url=f"https://example.com/{slug}",
        fetch_method="csv",
        license="CC BY 4.0",
        attribution="example",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=1),
        open_data=open_data,
    )
    return replace(base, **overrides)


@dataclass
class FakeAdapter:
    spec: SourceSpec
    records: list[Record]
    body: bytes = b"v1"
    calls: list[str] = field(default_factory=list)

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        return [FetchResult(url=self.spec.url, status=200, content_type="text/csv", body=self.body)]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        self.calls.append(document.body.decode())
        return self.records


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 12, 9, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.value += timedelta(seconds=1)
        return self.value


class RealClock(Clock):
    def __init__(self) -> None:
        self.value = datetime.now(UTC)


def runner(repo: Repository) -> Runner:
    return Runner(repo=repo, fetcher=None, store=MemoryStore(), today=lambda: date(2026, 12, 9), now=Clock())


def library(**overrides) -> PlaceRecord:
    data = dict(
        kind="facility",
        external_key="lib-1",
        source_url="https://example.com/lib",
        name="テスト図書館",
        city_slug="yokohama-naka",
        category_slug="library",
        address="神奈川県横浜市中区大和町1-1",
        latitude=35.45,
        longitude=139.64,
        hours_text="9:00〜17:00",
    )
    data.update(overrides)
    return PlaceRecord(**data)


def row(repo: Repository, sql: str, *params):
    with repo.conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def entity(repo: Repository, source_slug: str, key: str):
    return row(
        repo,
        """
        select e.*, e.status::text as status_text from public.entities e
        join public.entity_sources s on s.entity_id = e.id
        join public.sources src on src.id = s.source_id
        where src.slug = %s and s.external_key = %s
        """,
        source_slug,
        key,
    )


def open_reviews(repo: Repository, entity_id) -> list[str]:
    with repo.conn.cursor() as cur:
        cur.execute(
            "select reason::text as reason from public.review_queue where entity_id = %s and state = 'open' order by 1",
            (entity_id,),
        )
        return [r["reason"] for r in cur.fetchall()]


def auto_approved(repo: Repository, entity_id) -> list[str]:
    with repo.conn.cursor() as cur:
        cur.execute(
            "select distinct reason::text as reason from public.review_queue where entity_id = %s"
            " and state = 'approved' and resolution ->> 'auto' = 'true' and resolved_at is not null order by 1",
            (entity_id,),
        )
        return [r["reason"] for r in cur.fetchall()]


def test_open_data_record_is_published_with_its_source_and_history(repo):
    summary = runner(repo).run(FakeAdapter(spec("t-od", True), [library()]))
    assert (summary.status, summary.created) == ("succeeded", 1)
    e = entity(repo, "t-od", "lib-1")
    assert e["status_text"] == "published"
    assert e["verification"] == "open_data"
    assert e["field_origins"]["hours_text"]["by"] == "open_data"
    assert open_reviews(repo, e["id"]) == []
    revision = row(
        repo, "select reason, actor::text as actor from public.entity_revisions where entity_id = %s", e["id"]
    )
    assert (revision["reason"], revision["actor"]) == ("created", "open_data")


def test_a_hand_checked_place_shows_the_time_it_was_checked_and_not_the_time_it_was_loaded(repo):
    first = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    later = datetime(2026, 12, 5, 3, 0, tzinfo=UTC)
    run = runner(repo)
    source = spec("t-checked", False)
    run.run(FakeAdapter(source, [library(verified_at=first)]))
    assert entity(repo, "t-checked", "lib-1")["last_verified_at"] == first
    assert "verified_at" not in entity(repo, "t-checked", "lib-1")["field_origins"]

    run.force = True
    run.run(FakeAdapter(source, [library(verified_at=first)]))
    assert entity(repo, "t-checked", "lib-1")["last_verified_at"] == first

    run.run(FakeAdapter(source, [library(verified_at=later)], body=b"v2"))
    assert entity(repo, "t-checked", "lib-1")["last_verified_at"] == later

    run.run(FakeAdapter(source, [library(verified_at=later, hours_text="10:00〜18:00")], body=b"v3"))
    assert entity(repo, "t-checked", "lib-1")["last_verified_at"] == later


def test_a_corrected_fact_checked_again_moves_the_checked_time_forward(repo):
    run = runner(repo)
    source = spec("t-rechecked", False)
    run.run(FakeAdapter(source, [library(verified_at=datetime(2026, 12, 1, 3, 0, tzinfo=UTC))]))
    again = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    run.run(FakeAdapter(source, [library(verified_at=again, hours_text="10:00〜18:00")], body=b"v2"))
    e = entity(repo, "t-rechecked", "lib-1")
    assert e["last_verified_at"] == again


def test_loading_the_list_again_never_moves_the_checked_time_back_behind_a_later_check_by_an_admin(repo):
    run = runner(repo)
    source = spec("t-newer", False)
    checked = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    run.run(FakeAdapter(source, [library(verified_at=checked)]))
    by_admin = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    entity_id = entity(repo, "t-newer", "lib-1")["id"]
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set last_verified_at = %s where id = %s", (by_admin, entity_id))

    run.run(FakeAdapter(source, [library(verified_at=checked)], body=b"v2"))
    assert entity(repo, "t-newer", "lib-1")["last_verified_at"] == by_admin

    run.run(FakeAdapter(source, [library(verified_at=checked, hours_text="10:00〜18:00")], body=b"v3"))
    assert entity(repo, "t-newer", "lib-1")["last_verified_at"] == by_admin


def test_a_check_that_disagrees_with_a_value_an_admin_set_counts_as_fetched_but_not_as_verified(repo):
    run = runner(repo)
    source = spec("t-disagree", False)
    checked = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    run.run(FakeAdapter(source, [library(verified_at=checked)]))
    before = entity(repo, "t-disagree", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute("update public.places set hours_text = '9:00〜19:00' where entity_id = %s", (before["id"],))
        cur.execute(
            "update public.entities set field_origins = field_origins || %s where id = %s",
            (Jsonb({"hours_text": {"by": "human"}}), before["id"]),
        )
    again = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    run.run(FakeAdapter(source, [library(verified_at=again)], body=b"v2"))
    after = entity(repo, "t-disagree", "lib-1")
    assert after["last_fetched_at"] > before["last_fetched_at"]
    assert after["last_verified_at"] == checked

    run.run(FakeAdapter(source, [library(verified_at=again, closed_days_text="月曜日")], body=b"v3"))
    assert entity(repo, "t-disagree", "lib-1")["last_verified_at"] == checked


def add_harbor_area(repo: Repository) -> None:
    with repo.conn.cursor() as cur:
        cur.execute(
            "insert into public.areas (slug, name, boundary, towns) values ('t-harbor', 'テスト港周辺',"
            " extensions.st_buffer(extensions.st_makepoint(139.6325, 35.4575)::extensions.geography, 500),"
            " array['みなとみらい'])"
        )
        cur.execute(
            "insert into public.area_cities (area_id, city_id) select a.id, c.id from public.areas a, public.cities c"
            " where a.slug = 't-harbor' and c.slug = 'yokohama-nishi'"
        )


def test_place_inside_an_area_is_linked_to_it(repo):
    add_harbor_area(repo)
    runner(repo).run(FakeAdapter(spec("t-area", True), [library(latitude=35.4575, longitude=139.6325)]))
    e = entity(repo, "t-area", "lib-1")
    linked = row(
        repo,
        "select a.slug from public.entity_areas ea join public.areas a on a.id = ea.area_id where ea.entity_id = %s",
        e["id"],
    )
    assert linked["slug"] == "t-harbor"


def test_place_without_a_location_joins_the_area_of_its_address_town(repo):
    add_harbor_area(repo)
    address = "神奈川県横浜市西区みなとみらい三丁目1番1号"
    record = library(city_slug="yokohama-nishi", address=address, latitude=None, longitude=None)
    runner(repo).run(FakeAdapter(spec("t-town", True), [record]))
    e = entity(repo, "t-town", "lib-1")
    linked = row(
        repo,
        "select a.slug from public.entity_areas ea join public.areas a on a.id = ea.area_id where ea.entity_id = %s",
        e["id"],
    )
    assert linked["slug"] == "t-harbor"


def test_site_records_are_published_at_once_and_their_new_review_is_approved_automatically(repo):
    event = EventRecord(
        external_key="ev-1",
        source_url="https://example.com/ev",
        name="冬祭り",
        city_slug="kawasaki-nakahara",
        occurrences=[Occurrence(starts_on=date(2026, 12, 20), ends_on=date(2026, 12, 20))],
    )
    runner(repo).run(FakeAdapter(spec("t-site", False, fetch_method="json"), [event]))
    e = entity(repo, "t-site", "ev-1")
    assert e["status_text"] == "published"
    assert e["published_at"] is not None
    assert e["verification"] == "rule_extracted"
    assert open_reviews(repo, e["id"]) == []
    assert auto_approved(repo, e["id"]) == ["new"]
    occurrences = row(repo, "select count(*) as n from public.event_occurrences where event_id = %s", e["id"])
    assert occurrences["n"] == 1


def test_running_the_same_content_twice_does_not_duplicate_or_reextract(repo):
    adapter = FakeAdapter(spec("t-twice", True), [library()])
    r = runner(repo)
    r.run(adapter)
    r.run(adapter)
    assert adapter.calls == ["v1"]
    count = row(
        repo,
        "select count(*) as n from public.entity_sources s"
        " join public.sources src on src.id = s.source_id where src.slug = 't-twice'",
    )
    assert count["n"] == 1


@dataclass
class RecordingStore(MemoryStore):
    puts: list[str] = field(default_factory=list)

    def put(self, path: str, body: bytes, content_type: str | None) -> None:
        self.puts.append(path)
        super().put(path, body, content_type)


class NextDayClock(Clock):
    def next_day(self) -> None:
        self.value += timedelta(days=1)


def test_a_document_with_the_same_content_is_stored_once_and_later_days_point_to_that_file(repo):
    adapter = FakeAdapter(spec("t-store", True), [library()])
    store, clock = RecordingStore(), NextDayClock()
    r = replace(runner(repo), store=store, now=clock)
    r.run(adapter)
    clock.next_day()
    r.run(adapter)
    clock.next_day()
    r.run(replace(adapter, body=b"v2"))
    assert len(store.puts) == 2
    with repo.conn.cursor() as cur:
        cur.execute(
            "select d.storage_path, d.changed from public.source_documents d"
            " join public.sources s on s.id = d.source_id where s.slug = 't-store' order by d.fetched_at"
        )
        documents = cur.fetchall()
    assert [d["storage_path"] for d in documents] == [store.puts[0], store.puts[0], store.puts[1]]
    assert [d["changed"] for d in documents] == [True, False, True]
    assert all(d["storage_path"] in store.objects for d in documents)


def test_minor_source_changes_update_quietly_and_address_changes_are_recorded_as_auto_approved(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-change", True), [library()]))
    r.run(FakeAdapter(spec("t-change", True), [library(hours_text="9:00〜18:00")], body=b"v2"))
    e = entity(repo, "t-change", "lib-1")
    hours = row(repo, "select hours_text from public.places where entity_id = %s", e["id"])
    assert hours["hours_text"] == "9:00〜18:00"
    assert open_reviews(repo, e["id"]) == []
    r.run(
        FakeAdapter(
            spec("t-change", True), [library(hours_text="9:00〜18:00", address="神奈川県横浜市中区別1")], body=b"v3"
        )
    )
    assert open_reviews(repo, e["id"]) == []
    assert auto_approved(repo, e["id"]) == ["important_change"]
    assert entity(repo, "t-change", "lib-1")["status_text"] == "published"


def test_values_confirmed_by_a_human_are_not_overwritten_by_the_source(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-human", True), [library()]))
    e = entity(repo, "t-human", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute("update public.places set hours_text = '人が確かめた時間' where entity_id = %s", (e["id"],))
        cur.execute(
            "update public.entities set field_origins = field_origins || %s::jsonb where id = %s",
            ('{"hours_text": {"by": "human"}}', e["id"]),
        )
    r.run(FakeAdapter(spec("t-human", True), [library(hours_text="9:00〜20:00")], body=b"v2"))
    hours = row(repo, "select hours_text from public.places where entity_id = %s", e["id"])
    assert hours["hours_text"] == "人が確かめた時間"
    assert open_reviews(repo, e["id"]) == []
    assert auto_approved(repo, e["id"]) == ["important_change"]


def mark_human(repo: Repository, entity_id, *fields: str) -> None:
    origins = {name: {"by": "human"} for name in fields}
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.entities set field_origins = field_origins || %s where id = %s",
            (Jsonb(origins), entity_id),
        )


def test_a_human_value_is_kept_when_another_field_of_the_same_place_changes_at_the_source(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-human-mix", True), [library()]))
    e = entity(repo, "t-human-mix", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute("update public.places set hours_text = '人が確かめた時間' where entity_id = %s", (e["id"],))
    mark_human(repo, e["id"], "hours_text")
    r.run(FakeAdapter(spec("t-human-mix", True), [library(hours_text="9:00〜20:00", fee_text="無料")], body=b"v2"))
    place = row(repo, "select hours_text, fee_text from public.places where entity_id = %s", e["id"])
    assert (place["hours_text"], place["fee_text"]) == ("人が確かめた時間", "無料")
    origins = entity(repo, "t-human-mix", "lib-1")["field_origins"]
    assert (origins["hours_text"]["by"], origins["fee_text"]["by"]) == ("human", "open_data")


def test_a_coordinate_confirmed_by_a_human_is_kept_when_the_source_moves_the_place(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-human-loc", True), [library()]))
    e = entity(repo, "t-human-loc", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.places set location = extensions.st_setsrid(extensions.st_makepoint(139.55, 35.48), 4326)"
            "::extensions.geography where entity_id = %s",
            (e["id"],),
        )
    mark_human(repo, e["id"], "latitude")
    moved = library(latitude=35.46, longitude=139.65, address="神奈川県横浜市中区別1")
    r.run(FakeAdapter(spec("t-human-loc", True), [moved], body=b"v2"))
    place = row(
        repo,
        "select address, extensions.st_y(location::extensions.geometry) as latitude,"
        " extensions.st_x(location::extensions.geometry) as longitude from public.places where entity_id = %s",
        e["id"],
    )
    assert place["address"] == "神奈川県横浜市中区別1"
    assert (round(place["latitude"], 4), round(place["longitude"], 4)) == (35.48, 139.65)


def test_human_confirmed_dates_and_their_event_bounds_are_kept_when_another_field_of_the_event_changes(repo):
    def event(**overrides) -> EventRecord:
        data = dict(
            external_key="ev-human",
            source_url="https://example.com/ev",
            name="冬祭り",
            city_slug="kawasaki-nakahara",
            venue_name="中原市民館",
            occurrences=[Occurrence(starts_on=date(2026, 12, 20), ends_on=date(2026, 12, 20))],
        )
        data.update(overrides)
        return EventRecord(**data)

    r = runner(repo)
    source = spec("t-human-ev", False, fetch_method="json")
    r.run(FakeAdapter(source, [event()]))
    e = entity(repo, "t-human-ev", "ev-human")
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.event_occurrences set starts_on = '2026-12-27', ends_on = '2026-12-27' where event_id = %s",
            (e["id"],),
        )
        cur.execute(
            "update public.events set starts_at = '2026-12-27 00:00+09', ends_at = '2026-12-27 23:59+09'"
            " where entity_id = %s",
            (e["id"],),
        )
    mark_human(repo, e["id"], "occurrences")
    moved = event(
        venue_name="中原区役所",
        occurrences=[Occurrence(starts_on=date(2026, 12, 21), ends_on=date(2026, 12, 21))],
    )
    r.run(FakeAdapter(source, [moved], body=b"v2"))
    detail = row(
        repo,
        "select venue_name, (starts_at at time zone 'Asia/Tokyo')::date as starts_on,"
        " (ends_at at time zone 'Asia/Tokyo')::date as ends_on from public.events where entity_id = %s",
        e["id"],
    )
    assert (detail["venue_name"], detail["starts_on"], detail["ends_on"]) == (
        "中原区役所",
        date(2026, 12, 27),
        date(2026, 12, 27),
    )
    occurrence = row(repo, "select starts_on from public.event_occurrences where event_id = %s", e["id"])
    assert occurrence["starts_on"] == date(2026, 12, 27)


def test_event_bounds_follow_the_source_dates_when_the_dates_are_not_confirmed_by_a_human(repo):
    event = EventRecord(
        external_key="ev-moved",
        source_url="https://example.com/ev",
        name="冬祭り",
        city_slug="kawasaki-nakahara",
        occurrences=[Occurrence(starts_on=date(2026, 12, 20), ends_on=date(2026, 12, 20))],
    )
    moved = event.model_copy(
        update={"occurrences": [Occurrence(starts_on=date(2026, 12, 21), ends_on=date(2026, 12, 22))]}
    )
    r = runner(repo)
    source = spec("t-moved-ev", False, fetch_method="json")
    r.run(FakeAdapter(source, [event]))
    r.run(FakeAdapter(source, [moved], body=b"v2"))
    e = entity(repo, "t-moved-ev", "ev-moved")
    detail = row(
        repo,
        "select (starts_at at time zone 'Asia/Tokyo')::date as starts_on,"
        " (ends_at at time zone 'Asia/Tokyo')::date as ends_on from public.events where entity_id = %s",
        e["id"],
    )
    assert (detail["starts_on"], detail["ends_on"]) == (date(2026, 12, 21), date(2026, 12, 22))


def test_an_event_that_runs_past_midnight_is_saved_and_published_instead_of_being_refused_by_the_database(repo):
    event = EventRecord(
        external_key="ev-overnight",
        source_url="https://example.com/ev",
        name="年越しの集い",
        city_slug="kawasaki-nakahara",
        occurrences=[
            Occurrence(starts_on=date(2026, 12, 31), ends_on=date(2026, 12, 31), start_time=time(23), end_time=time(1))
        ],
    )
    summary = runner(repo).run(FakeAdapter(spec("t-overnight", False, fetch_method="json"), [event]))
    assert (summary.created, summary.errors) == (1, 0)
    assert entity(repo, "t-overnight", "ev-overnight")["status_text"] == "published"


@dataclass
class FailingAdapter(FakeAdapter):
    failures: list[Exception] = field(default_factory=list)

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        self.calls.append(document.body.decode())
        if self.failures:
            raise self.failures.pop(0)
        return self.records


def test_a_page_whose_extraction_failed_for_a_passing_reason_is_extracted_again_on_the_next_run(repo):
    adapter = FailingAdapter(spec("t-retry", True), [library()], failures=[RuntimeError("try again later")])
    r = runner(repo)
    first = r.run(adapter)
    assert (first.status, first.errors, first.created) == ("partial", 1, 0)
    error = row(repo, "select stage, detail from public.job_errors where message like %s", "%try again later%")
    assert (error["stage"], error["detail"]) == ("extract", {"retry": True})
    second = r.run(adapter)
    assert (second.status, second.created) == ("succeeded", 1)
    assert adapter.calls == ["v1", "v1"]
    assert r.run(adapter).changed == 0
    assert adapter.calls == ["v1", "v1"]


def test_a_published_record_does_not_go_stale_while_the_changed_page_keeps_failing_to_extract(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-retry-stale", True), [library()]))
    failing = FailingAdapter(
        spec("t-retry-stale", True),
        [library(hours_text="9:00〜18:00")],
        body=b"v2",
        failures=[RuntimeError("api down"), RuntimeError("api down")],
    )
    assert r.run(failing).status == "partial"
    assert r.run(failing).status == "partial"
    assert r.run(failing).status == "succeeded"
    assert failing.calls == ["v2", "v2", "v2"]
    e = entity(repo, "t-retry-stale", "lib-1")
    assert e["status_text"] == "published"
    place = row(repo, "select hours_text from public.places where entity_id = %s", e["id"])
    assert place["hours_text"] == "9:00〜18:00"


def add_category(repo: Repository, slug: str) -> Repository:
    with repo.conn.cursor() as cur:
        cur.execute(
            "insert into public.categories (kind, slug, name) values ('facility', %s, %s)",
            (slug, slug),
        )
    return RolledBackRepository(repo.conn)


def test_records_whose_category_is_not_in_the_database_yet_are_read_again_each_run_until_it_is_added(repo):
    source = spec("t-late-category", True)
    r = runner(repo)
    r.run(FakeAdapter(source, [library()]))
    adapter = FakeAdapter(source, [library(category_slug="t-late")], body=b"v2")
    for _ in range(3):
        assert r.run(adapter).errors == 1
    assert entity(repo, "t-late-category", "lib-1")["status_text"] == "published"
    after = replace(r, repo=add_category(repo, "t-late"))
    assert after.run(adapter).updated == 1
    assert after.run(adapter).changed == 0


def test_a_forced_reread_that_lacks_a_category_is_read_again_though_an_older_read_of_the_same_page_succeeded(repo):
    source = spec("t-forced-category", True)
    other = library(external_key="lib-2", name="別の公民館", address="横浜市中区2", latitude=None, longitude=None)
    r = runner(repo)
    r.run(FakeAdapter(source, [library(), other]))
    adapter = FakeAdapter(source, [library(category_slug="t-forced"), other])
    assert replace(r, force=True).run(adapter).errors == 1
    for _ in range(3):
        assert r.run(adapter).errors == 1
    for key in ("lib-1", "lib-2"):
        assert entity(repo, "t-forced-category", key)["status_text"] == "published"
    assert replace(r, repo=add_category(repo, "t-forced")).run(adapter).updated == 1


def test_a_record_that_fails_for_any_other_reason_does_not_make_its_page_be_read_again(repo, monkeypatch):
    adapter = FakeAdapter(spec("t-broken-record", True), [library()])
    r = runner(repo)
    monkeypatch.setattr(repo, "create_entity", lambda *args, **kwargs: 1 / 0)
    assert r.run(adapter).errors == 1
    assert r.run(adapter).changed == 0


def test_a_page_whose_records_fail_validation_is_not_extracted_again_until_its_text_changes(repo):
    try:
        PlaceRecord.model_validate({})
    except ValidationError as error:
        invalid = error
    adapter = FailingAdapter(spec("t-invalid", True), [library()], failures=[invalid])
    r = runner(repo)
    assert r.run(adapter).errors == 1
    assert r.run(adapter).changed == 0
    assert adapter.calls == ["v1"]


def test_a_page_that_failed_for_a_permanent_reason_is_not_extracted_again_until_its_text_changes(repo):
    adapter = FailingAdapter(spec("t-permanent", True), [library()], failures=[PermanentExtractError("too long")])
    r = runner(repo)
    assert r.run(adapter).errors == 1
    error = row(repo, "select detail from public.job_errors where message like %s", "%too long%")
    assert error["detail"] == {"retry": False}
    second = r.run(adapter)
    assert (second.errors, second.changed) == (0, 0)
    assert adapter.calls == ["v1"]
    r.run(replace(adapter, body=b"v2"))
    assert adapter.calls == ["v1", "v2"]


def test_records_missing_from_the_source_twice_become_stale_but_are_not_deleted(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-missing", True), [library()]))
    r.run(FakeAdapter(spec("t-missing", True), [], body=b"v2"))
    assert entity(repo, "t-missing", "lib-1")["status_text"] == "published"
    r.run(FakeAdapter(spec("t-missing", True), [], body=b"v3"))
    e = entity(repo, "t-missing", "lib-1")
    assert e["status_text"] == "stale"
    assert open_reviews(repo, e["id"]) == []
    assert auto_approved(repo, e["id"]) == ["stale"]


def go_stale(r: Runner, source: SourceSpec) -> None:
    r.run(FakeAdapter(source, [library()]))
    r.run(FakeAdapter(source, [], body=b"v2"))
    r.run(FakeAdapter(source, [], body=b"v3"))


@pytest.mark.parametrize("changes", [{}, {"hours_text": "9:00〜18:00"}], ids=["unchanged", "changed"])
def test_a_stale_record_that_is_back_in_its_source_is_published_again_and_the_history_says_so(repo, changes):
    r = runner(repo)
    source = spec("t-back", True)
    go_stale(r, source)
    assert entity(repo, "t-back", "lib-1")["status_text"] == "stale"
    r.run(FakeAdapter(source, [library(**changes)], body=b"v4"))
    e = entity(repo, "t-back", "lib-1")
    assert e["status_text"] == "published"
    revision = row(
        repo,
        "select actor::text as actor, changes from public.entity_revisions"
        " where entity_id = %s and reason = 'found in source again'",
        e["id"],
    )
    assert revision == {"actor": "system", "changes": {"status": {"before": "stale", "after": "published"}}}
    r.run(FakeAdapter(source, [], body=b"v5"))
    assert entity(repo, "t-back", "lib-1")["status_text"] == "published"


@dataclass
class PagesAdapter(FakeAdapter):
    pages: tuple[str, ...] = ("a", "b")

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        return [FetchResult(url=f"https://example.com/{p}", status=200, content_type="", body=b"x") for p in self.pages]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return self.records if document.url.endswith("/a") else []


def test_a_stale_record_is_published_again_when_its_page_is_listed_again_with_the_same_text(repo):
    r = runner(repo)
    adapter = PagesAdapter(spec("t-relisted", True), [library()])
    r.run(adapter)
    for _ in range(2):
        r.run(replace(adapter, pages=("b",)))
    assert entity(repo, "t-relisted", "lib-1")["status_text"] == "stale"
    assert r.run(adapter).changed == 0
    assert entity(repo, "t-relisted", "lib-1")["status_text"] == "published"


@dataclass
class EventPagesAdapter(FakeAdapter):
    alive: tuple[str, ...] = ()

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        return [FetchResult(url=url, status=200, content_type="", body=b"page") for url in self.alive]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [record for record in self.records if record.source_url == document.url]


def upcoming_event(**overrides) -> EventRecord:
    day = datetime.now(JST).date() + timedelta(days=30)
    url = "https://example.com/e/1.html"
    data = dict(
        kind="event",
        external_key=url,
        source_url=url,
        name="一覧から外れたイベント",
        city_slug="kawasaki-saiwai",
        occurrences=[Occurrence(starts_on=day, ends_on=day)],
    )
    data.update(overrides)
    return EventRecord(**data)


def test_a_day_when_the_event_page_could_not_be_read_does_not_erase_what_it_said_but_a_removed_fee_is_erased(repo):
    r = replace(runner(repo), now=RealClock())
    source = spec("t-unread", False)
    known = dict(fee_text="500円", is_free=False, audiences=["5歳以上"], category_slug="kids")
    known["official_url"] = "https://example.com/e/1.html"
    fee = "select fee_text, is_free, audiences from public.events where entity_id = %s"
    r.run(FakeAdapter(source, [upcoming_event(**known)]))
    event_id = entity(repo, "t-unread", "https://example.com/e/1.html")["id"]
    unread = upcoming_event(flags=["page_unread"], venue_name="公民館", official_url=None)
    r.run(FakeAdapter(source, [unread], body=b"v2"))
    assert row(repo, fee, event_id) == {"fee_text": "500円", "is_free": False, "audiences": ["5歳以上"]}
    assert row(repo, "select venue_name from public.events where entity_id = %s", event_id)["venue_name"] == "公民館"
    link = "select official_url from public.events where entity_id = %s"
    assert row(repo, link, event_id)["official_url"] is not None
    r.run(FakeAdapter(source, [upcoming_event(venue_name="公民館")], body=b"v3"))
    assert row(repo, fee, event_id)["fee_text"] is None


def test_an_audience_and_category_the_page_no_longer_states_are_removed_but_a_category_given_by_name_stays(repo):
    r = replace(runner(repo), now=RealClock())
    source = spec("t-dropped", False)
    current = "select v.audiences, e.category_id from public.entities e join public.events v on v.entity_id = e.id"
    current += " where e.id = %s"
    read = ["page_read"]
    r.run(FakeAdapter(source, [upcoming_event(flags=read, audiences=["5歳以上"], category_slug="kids")]))
    event_id = entity(repo, "t-dropped", "https://example.com/e/1.html")["id"]
    r.run(FakeAdapter(source, [upcoming_event(flags=read)], body=b"v2"))
    assert row(repo, current, event_id) == {"audiences": [], "category_id": None}
    assert repo.set_event_category(event_id, "kids")
    r.run(FakeAdapter(source, [upcoming_event(flags=read, venue_name="公民館")], body=b"v3"))
    assert row(repo, current, event_id)["category_id"] is not None


@dataclass
class KnownPlacesAdapter(FakeAdapter):
    listed: tuple[str, ...] = ("lib-1", "lib-2")
    open: tuple[str, ...] = ("lib-1", "lib-2")
    known: dict[str, str] = field(default_factory=dict)
    handed: list[dict[str, str]] = field(default_factory=list)

    def with_known_places(self, places: dict[str, str]) -> "KnownPlacesAdapter":
        self.handed.append(dict(places))
        return replace(self, known=dict(places))

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        keys = [key for key in dict.fromkeys([*self.listed, *self.known]) if key in self.open]
        return [
            FetchResult(url=f"https://example.com/{key}", status=200, content_type="", body=b"page") for key in keys
        ]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [record for record in self.records if document.url.endswith(f"/{record.external_key}")]


def test_a_place_without_an_event_on_the_list_stays_published_and_goes_stale_only_once_its_own_page_is_gone(repo):
    r = runner(repo)
    places = [library(), library(external_key="lib-2", name="見本地域ケアプラザ")]
    adapter = KnownPlacesAdapter(spec("t-quiet", True), places)
    r.run(adapter)
    for _ in range(3):
        r.run(replace(adapter, listed=("lib-1",)))
    assert entity(repo, "t-quiet", "lib-2")["status_text"] == "published"
    for _ in range(2):
        r.run(replace(adapter, listed=("lib-1",), open=("lib-1",)))
    assert entity(repo, "t-quiet", "lib-2")["status_text"] == "stale"
    r.run(replace(adapter, listed=("lib-1",)))
    assert entity(repo, "t-quiet", "lib-2")["status_text"] == "published"


def test_places_on_the_site_are_handed_over_by_key_and_name_but_not_those_a_human_took_off_the_site(repo):
    r = runner(repo)
    places = [library(), library(external_key="lib-2", name="見本地域ケアプラザ")]
    adapter = KnownPlacesAdapter(spec("t-known", True), places)
    r.run(adapter)
    off = entity(repo, "t-known", "lib-2")["id"]
    repo.conn.execute("update public.entities set status = 'archived' where id = %s", (off,))
    r.run(adapter)
    assert adapter.handed == [{}, {"lib-1": "テスト図書館"}]


def test_the_places_are_looked_up_before_the_commit_so_no_transaction_stays_open_while_the_pages_are_fetched(
    repo, monkeypatch
):
    steps = []
    looked_up, committed = repo.places_on_the_site, repo.commit
    monkeypatch.setattr(repo, "places_on_the_site", lambda source_id: steps.append("look up") or looked_up(source_id))
    monkeypatch.setattr(repo, "commit", lambda: steps.append("commit") or committed())

    class Watched(KnownPlacesAdapter):
        def fetch(self, fetcher) -> Sequence[FetchResult]:
            steps.append("fetch")
            return super().fetch(fetcher)

    runner(repo).run(Watched(spec("t-order", True), [library()], listed=("lib-1",)))
    assert steps[:3] == ["look up", "commit", "fetch"]


def test_a_stale_record_stays_stale_while_another_of_its_sources_still_lacks_it_so_it_does_not_flip_daily(repo):
    r = runner(repo)
    source = spec("t-one-of-two", True)
    go_stale(r, source)
    e = entity(repo, "t-one-of-two", "lib-1")
    other = repo.upsert_source(spec("t-two-of-two", True))
    with repo.conn.cursor() as cur:
        cur.execute(
            "insert into public.entity_sources (entity_id, source_id, external_key, source_url, last_seen_at,"
            " missed_count) values (%s, %s, 'lib-1', 'https://example.com/other', now(), 2)",
            (e["id"], other),
        )
    r.run(FakeAdapter(source, [library()], body=b"v4"))
    assert entity(repo, "t-one-of-two", "lib-1")["status_text"] == "stale"


def test_a_record_an_admin_archived_stays_archived_though_its_source_still_lists_it(repo):
    r = runner(repo)
    source = spec("t-archived-back", True)
    go_stale(r, source)
    e = entity(repo, "t-archived-back", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'archived' where id = %s", (e["id"],))
    r.run(FakeAdapter(source, [library()], body=b"v4"))
    assert entity(repo, "t-archived-back", "lib-1")["status_text"] == "archived"


def test_a_stale_record_a_human_checked_and_published_stays_published_while_its_source_still_lacks_it(repo):
    r = runner(repo)
    source = spec("t-checked", True)
    go_stale(r, source)
    e = entity(repo, "t-checked", "lib-1")
    human_sets_status(repo, e["id"], "published", r.now())
    r.run(FakeAdapter(source, [], body=b"v4"))
    r.run(FakeAdapter(source, [], body=b"v5"))
    assert entity(repo, "t-checked", "lib-1")["status_text"] == "published"
    assert auto_approved(repo, e["id"]) == ["stale"]


def test_a_record_a_human_published_turns_stale_again_when_it_comes_back_and_then_goes_missing_twice(repo):
    r = runner(repo)
    source = spec("t-checked-again", True)
    go_stale(r, source)
    human_sets_status(repo, entity(repo, "t-checked-again", "lib-1")["id"], "published", r.now())
    r.run(FakeAdapter(source, [library()], body=b"v4"))
    r.run(FakeAdapter(source, [], body=b"v5"))
    assert entity(repo, "t-checked-again", "lib-1")["status_text"] == "published"
    r.run(FakeAdapter(source, [], body=b"v6"))
    assert entity(repo, "t-checked-again", "lib-1")["status_text"] == "stale"


def test_a_record_a_human_published_before_it_went_missing_still_turns_stale(repo):
    r = runner(repo)
    source = spec("t-checked-before", True)
    r.run(FakeAdapter(source, [library()]))
    human_sets_status(repo, entity(repo, "t-checked-before", "lib-1")["id"], "published", r.now())
    r.run(FakeAdapter(source, [], body=b"v2"))
    r.run(FakeAdapter(source, [], body=b"v3"))
    assert entity(repo, "t-checked-before", "lib-1")["status_text"] == "stale"


def test_a_record_a_human_published_turns_stale_only_once_another_of_its_sources_has_lacked_it_twice(repo):
    r = runner(repo)
    first, second = spec("t-checked-first", True), spec("t-checked-second", True)
    go_stale(r, first)
    e = entity(repo, "t-checked-first", "lib-1")
    second_id = repo.upsert_source(second)
    with repo.conn.cursor() as cur:
        cur.execute(
            "insert into public.entity_sources (entity_id, source_id, external_key, source_url, last_seen_at)"
            " values (%s, %s, 'lib-1', 'https://example.com/second', %s)",
            (e["id"], second_id, r.now()),
        )
    human_sets_status(repo, e["id"], "published", r.now())
    r.run(FakeAdapter(second, [], body=b"w1"))
    r.run(FakeAdapter(first, [], body=b"v4"))
    assert entity(repo, "t-checked-first", "lib-1")["status_text"] == "published"
    r.run(FakeAdapter(second, [], body=b"w2"))
    assert entity(repo, "t-checked-first", "lib-1")["status_text"] == "stale"


def test_sources_that_need_permission_are_registered_but_never_fetched(repo):
    adapter = FakeAdapter(spec("t-perm", False, permission_required=True, commercial_use="unknown"), [library()])
    summary = runner(repo).run(adapter)
    assert summary.messages == ["source is disabled"]
    assert adapter.calls == []
    source = row(repo, "select enabled from public.sources where slug = 't-perm'")
    assert source["enabled"] is False


def test_an_invalid_record_is_logged_and_does_not_stop_the_others(repo):
    class Broken(FakeAdapter):
        def extract(self, document, context):
            return [library(), library(external_key="lib-2", name="二つ目", city_slug="no-such-city")]

    summary = runner(repo).run(Broken(spec("t-broken", True), []))
    assert summary.created == 2
    second = entity(repo, "t-broken", "lib-2")
    assert second["city_id"] is None
    assert open_reviews(repo, second["id"]) == []


class CountingRepository(RolledBackRepository):
    waits = 0

    def _one(self, sql, params=()):
        self.waits += 1
        return super()._one(sql, params)

    def _all(self, sql, params=()):
        self.waits += 1
        return super()._all(sql, params)


def many_places(count: int, **overrides) -> list[Record]:
    return [
        library(external_key=f"lib-{n}", name=f"公民館{n}号", latitude=35.3 + n / 500, **overrides)
        for n in range(count)
    ]


def test_a_long_list_is_saved_without_waiting_for_the_database_at_each_record(repo):
    far = CountingRepository(repo.conn)
    r = runner(far)
    source = spec("t-long-list", True)
    assert r.run(FakeAdapter(source, many_places(120))).created == 120
    assert far.waits < 40
    far.waits = 0
    assert r.run(FakeAdapter(source, many_places(120, hours_text="10:00〜18:00"), body=b"v2")).updated == 120
    assert far.waits < 40


def test_one_record_the_database_refuses_in_a_long_list_is_logged_and_the_others_are_saved_and_counted_once(repo):
    records = many_places(60)
    records[30] = library(external_key="lib-30", name="拒まれる館")
    records[31] = library(external_key="lib-31", name="カテゴリの無い館", category_slug="no-such-category")
    repo.conn.execute("alter table public.entities add constraint t_refused check (name <> '拒まれる館')")
    summary = runner(repo).run(FakeAdapter(spec("t-one-refused", True), records))
    assert (summary.records, summary.created, summary.errors) == (60, 58, 2)
    assert entity(repo, "t-one-refused", "lib-59")["status_text"] == "published"


def test_a_key_listed_twice_in_one_document_is_saved_as_one_place(repo):
    summary = runner(repo).run(FakeAdapter(spec("t-twice", True), [library(), library(hours_text="10:00〜18:00")]))
    assert (summary.created, summary.updated, summary.errors) == (1, 1, 0)


def test_the_same_place_listed_twice_in_one_document_becomes_one_candidate(repo):
    runner(repo).run(FakeAdapter(spec("t-pair", True), [library(), library(external_key="lib-2")]))
    assert candidate_count(repo, entity(repo, "t-pair", "lib-2")["id"]) == 1


def test_a_morning_and_an_afternoon_session_of_the_same_day_are_both_saved_and_reading_them_again_is_no_change(repo):
    day = date(2036, 12, 20)
    sessions = [
        Occurrence(starts_on=day, ends_on=day, start_time=time(10), end_time=time(11)),
        Occurrence(starts_on=day, ends_on=day, start_time=time(14), end_time=time(15)),
    ]
    event = EventRecord(
        external_key="ev-twice",
        source_url="https://example.com/ev",
        name="おはなし会",
        city_slug="yokohama-nishi",
        occurrences=sessions,
    )
    r = runner(repo)
    source = spec("t-sessions", False, fetch_method="json")
    r.run(FakeAdapter(source, [event]))
    public_id = entity(repo, "t-sessions", "ev-twice")["public_id"]
    shown = row(repo, "select public.get_entity(%s) as entity", public_id)["entity"]["event"]["occurrences"]
    assert [(o["start_time"], o["end_time"]) for o in shown] == [("10:00:00", "11:00:00"), ("14:00:00", "15:00:00")]
    again = r.run(FakeAdapter(source, [event], body=b"v2"))
    assert (again.updated, again.unchanged) == (0, 1)


def test_two_sessions_of_an_event_cannot_start_at_the_same_time_or_both_lack_a_time_on_the_same_day(repo):
    runner(repo).run(FakeAdapter(spec("t-same-start", True, fetch_method="json"), [upcoming_event()]))
    event_id = entity(repo, "t-same-start", "https://example.com/e/1.html")["id"]
    insert = "insert into public.event_occurrences (event_id, starts_on, ends_on, start_time) values (%s, %s, %s, %s)"
    day = date(2036, 12, 20)
    for start in (time(10), None):
        repo.conn.execute(insert, (event_id, day, day, start))
        with pytest.raises(psycopg.errors.UniqueViolation), repo.conn.transaction():
            repo.conn.execute(insert, (event_id, day, day, start))


def test_a_summary_and_an_audience_the_source_gave_stay_when_it_later_gives_none(repo):
    r = runner(repo)
    source = spec("t-summary", False, fetch_method="json")
    r.run(FakeAdapter(source, [upcoming_event(summary="図書館の2階で開く。", audiences=["市民"])]))
    r.run(FakeAdapter(source, [upcoming_event(fee_text="500円")], body=b"v2"))
    e = entity(repo, "t-summary", "https://example.com/e/1.html")
    assert e["summary"] == "図書館の2階で開く。"
    detail = row(repo, "select audiences, fee_text from public.events where entity_id = %s", e["id"])
    assert detail == {"audiences": ["市民"], "fee_text": "500円"}


def test_the_same_place_from_two_sources_is_recorded_once_as_decided_different_without_a_review(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-dup-a", True), [library(name="横浜市中図書館")]))
    r.run(FakeAdapter(spec("t-dup-b", True), [library(name="横浜市 中図書館", latitude=35.4501)]))
    r.run(FakeAdapter(spec("t-dup-b", True), [library(name="横浜市 中図書館", latitude=35.4501)], body=b"v2"))
    first, second = entity(repo, "t-dup-a", "lib-1"), entity(repo, "t-dup-b", "lib-1")
    candidate = row(
        repo,
        "select count(*) as n, min(decision::text) as decision, bool_and(decided_at is not null) as decided"
        " from public.duplicate_candidates where %s in (entity_a, entity_b)",
        second["id"],
    )
    assert (candidate["n"], candidate["decision"], candidate["decided"]) == (1, "different", True)
    assert "duplicate" not in open_reviews(repo, second["id"])
    assert entity(repo, "t-dup-a", "lib-1")["status_text"] == first["status_text"]


def test_far_apart_places_with_the_same_name_are_not_candidates(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-far-a", True), [library(name="中央公民館")]))
    r.run(FakeAdapter(spec("t-far-b", True), [library(name="中央公民館", latitude=35.57)]))
    second = entity(repo, "t-far-b", "lib-1")
    assert open_reviews(repo, second["id"]) == []


def candidate_count(repo: Repository, entity_id) -> int:
    return row(
        repo, "select count(*) as n from public.duplicate_candidates where %s in (entity_a, entity_b)", entity_id
    )["n"]


def park(**overrides) -> PlaceRecord:
    data = dict(
        kind="spot",
        external_key="park-1",
        source_url="https://example.com/park",
        name="テスト運動公園",
        city_slug="kawasaki-nakahara",
        category_slug="park",
        address="神奈川県川崎市中原区等々力1番地1",
        latitude=None,
        longitude=None,
    )
    data.update(overrides)
    return PlaceRecord(**data)


def test_places_without_a_location_at_the_same_address_become_a_candidate(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-noloc-a", True), [park()]))
    r.run(
        FakeAdapter(
            spec("t-noloc-b", True), [park(kind="facility", category_slug=None, address="川崎市中原区等々力1-1")]
        )
    )
    assert candidate_count(repo, entity(repo, "t-noloc-b", "park-1")["id"]) == 1


def test_a_facility_inside_a_park_at_the_same_address_is_not_a_candidate(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-part-a", True), [park()]))
    r.run(FakeAdapter(spec("t-part-b", True), [park(name="テスト運動公園野球場")]))
    assert candidate_count(repo, entity(repo, "t-part-b", "park-1")["id"]) == 0


def test_a_record_missing_a_required_value_still_waits_for_a_human(repo):
    event = EventRecord(
        external_key="ev-blank", source_url="https://example.com/ev", name="日程のない催し", city_slug="kawasaki"
    )
    runner(repo).run(FakeAdapter(spec("t-blank", False, fetch_method="json"), [event]))
    e = entity(repo, "t-blank", "ev-blank")
    assert e["status_text"] == "pending_review"
    assert open_reviews(repo, e["id"]) == ["missing_required"]
    assert auto_approved(repo, e["id"]) == ["new"]


def test_scanning_finds_pairs_saved_before_the_rule_once_and_keeps_decisions(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-scan-a", True), [park()]))
    r.run(FakeAdapter(spec("t-scan-b", True), [park()]))
    first, second = entity(repo, "t-scan-a", "park-1")["id"], entity(repo, "t-scan-b", "park-1")["id"]
    with repo.conn.cursor() as cur:
        cur.execute("delete from public.duplicate_candidates where %s in (entity_a, entity_b)", (second,))
        cur.execute("delete from public.review_queue where entity_id = %s and reason = 'duplicate'", (second,))
    assert scan_duplicates(repo, ids=[first, second]) == 1
    assert scan_duplicates(repo, ids=[first, second]) == 0
    assert candidate_count(repo, second) == 1
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.duplicate_candidates set decision = 'different' where %s in (entity_a, entity_b)", (second,)
        )
    assert scan_duplicates(repo, ids=[first, second]) == 0


def test_an_event_is_linked_to_the_place_named_in_its_venue_and_inherits_its_area(repo):
    add_harbor_area(repo)
    r = runner(repo)
    r.run(
        FakeAdapter(
            spec("t-venue-place", True),
            [library(name="みなと駅前交流館", city_slug="yokohama-nishi", latitude=35.4575, longitude=139.6325)],
        )
    )
    event = EventRecord(
        external_key="ev-venue",
        source_url="https://example.com/ev",
        name="駅前の講座",
        city_slug="yokohama-nishi",
        venue_name="みなと駅前交流館 2階会議室",
        occurrences=[Occurrence(starts_on=date(2026, 12, 20), ends_on=date(2026, 12, 20))],
    )
    r.run(FakeAdapter(spec("t-venue-event", False, fetch_method="json"), [event]))
    place = entity(repo, "t-venue-place", "lib-1")
    linked = entity(repo, "t-venue-event", "ev-venue")
    detail = row(
        repo, "select place_id, location is not null as located from public.events where entity_id = %s", linked["id"]
    )
    assert (str(detail["place_id"]), detail["located"]) == (str(place["id"]), True)
    assert linked["field_origins"]["place_id"]["by"] == "rule"
    area = row(
        repo,
        "select a.slug from public.entity_areas ea join public.areas a on a.id = ea.area_id where ea.entity_id = %s",
        linked["id"],
    )
    assert area["slug"] == "t-harbor"


def two_halls() -> list[Record]:
    return [
        library(external_key="hall-a", name="みなと駅前会館"),
        library(external_key="hall-b", name="みなと海辺会館", address="神奈川県横浜市中区山下町2-1", latitude=35.44),
    ]


def lecture(venue_name: str | None, **overrides) -> EventRecord:
    data = dict(
        external_key="ev-hall",
        source_url="https://example.com/ev",
        name="市民の講座",
        city_slug="yokohama-naka",
        venue_name=venue_name,
        occurrences=[Occurrence(starts_on=date(2026, 12, 20), ends_on=date(2026, 12, 20))],
    )
    data.update(overrides)
    return EventRecord(**data)


def venue_of(repo: Repository) -> dict:
    return row(
        repo,
        """
        select p.name as place, extensions.st_y(ev.location::extensions.geometry) as latitude,
          array(select t.name from public.entity_relations r join public.entities t on t.id = r.to_id
                where r.from_id = ev.entity_id and r.relation = 'held_at') as held_at
        from public.events ev left join public.entities p on p.id = ev.place_id where ev.entity_id = %s
        """,
        entity(repo, "t-hall-event", "ev-hall")["id"],
    )


def test_an_event_moved_to_another_known_venue_points_to_the_new_place_and_no_longer_to_the_old_one(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館 2階")]))
    assert venue_of(repo) == {"place": "みなと駅前会館", "latitude": 35.45, "held_at": ["みなと駅前会館"]}
    r.run(FakeAdapter(source, [lecture("みなと海辺会館")], body=b"v2"))
    assert venue_of(repo) == {"place": "みなと海辺会館", "latitude": 35.44, "held_at": ["みなと海辺会館"]}


@pytest.mark.parametrize("moved_to", ["だれも知らない会場", None])
def test_an_event_moved_to_a_venue_that_is_not_a_known_place_is_linked_to_no_place(repo, moved_to):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館")]))
    r.run(FakeAdapter(source, [lecture(moved_to)], body=b"v2"))
    assert venue_of(repo) == {"place": None, "latitude": None, "held_at": []}


def test_a_position_given_by_the_source_stays_when_the_event_moves_to_an_unknown_venue(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    position = {"latitude": 35.38, "longitude": 139.55}
    r.run(FakeAdapter(source, [lecture("みなと駅前会館", **position)]))
    r.run(FakeAdapter(source, [lecture("だれも知らない会場", **position)], body=b"v2"))
    assert venue_of(repo) == {"place": None, "latitude": 35.38, "held_at": []}


@pytest.mark.parametrize("confirmed", ["place_id", "venue_name"])
def test_a_venue_or_a_place_confirmed_by_a_human_keeps_its_link_when_the_source_moves_the_event(repo, confirmed):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館")]))
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.entities set field_origins = field_origins || %s where id = %s",
            (Jsonb({confirmed: {"by": "human"}}), entity(repo, "t-hall-event", "ev-hall")["id"]),
        )
    r.run(FakeAdapter(source, [lecture("みなと海辺会館")], body=b"v2"))
    assert venue_of(repo)["place"] == "みなと駅前会館"


def test_a_position_taken_from_the_venue_is_not_a_change_when_the_same_event_is_read_again(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館")]))
    again = r.run(FakeAdapter(source, [lecture("みなと駅前会館")], body=b"v2"))
    assert (again.updated, again.unchanged) == (0, 1)
    assert venue_of(repo)["latitude"] == 35.45


@dataclass
class PageThatTimesOutAdapter(FakeAdapter):
    down: bool = False

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        page = "https://example.com/e/1.html"
        listing = FetchResult(url=self.spec.url, status=200, content_type="", body=b"list")
        if self.down:
            return FetchedDocuments([listing], [FetchFailure(page, "timed out")])
        return FetchedDocuments([listing, FetchResult(url=page, status=200, content_type="", body=b"page")])

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [record for record in self.records if record.source_url == document.url]


def test_an_event_page_that_times_out_is_recorded_and_keeps_its_published_event_from_going_stale(repo):
    r = runner(repo)
    adapter = PageThatTimesOutAdapter(spec("t-timeout", False), [upcoming_event()])
    r.run(adapter)
    for _ in range(3):
        summary = r.run(replace(adapter, down=True))
        assert (summary.status, summary.errors) == ("partial", 1)
    e = entity(repo, "t-timeout", "https://example.com/e/1.html")
    assert e["status_text"] == "published"
    source = row(repo, "select missed_count from public.entity_sources where entity_id = %s", e["id"])
    assert source["missed_count"] == 0
    error = row(
        repo,
        "select stage, detail from public.job_errors j join public.sources s on s.id = j.source_id"
        " where s.slug = 't-timeout' limit 1",
    )
    assert (error["stage"], error["detail"]) == ("fetch", {"url": "https://example.com/e/1.html"})


def festival(key: str, *days: date) -> EventRecord:
    return EventRecord(
        external_key=key,
        source_url=f"https://example.com/{key}",
        name=f"祭り {key}",
        city_slug="kawasaki-nakahara",
        venue_name="中原市民館",
        occurrences=[Occurrence(starts_on=day, ends_on=day) for day in days],
    )


def status_history(repo: Repository, entity_id) -> list[tuple[str, str, dict]]:
    with repo.conn.cursor() as cur:
        cur.execute(
            "select actor::text as actor, reason, changes -> 'status' as status from public.entity_revisions"
            " where entity_id = %s and changes ? 'status' and actor = 'system' order by created_at",
            (entity_id,),
        )
        return [(r["actor"], r["reason"], r["status"]) for r in cur.fetchall()]


def human_sets_status(repo: Repository, entity_id, status: str, at: datetime) -> None:
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = %s where id = %s", (status, entity_id))
        cur.execute(
            "insert into public.entity_revisions (entity_id, actor, reason, changes, created_at)"
            " values (%s, 'human', 'status changed by admin', %s, %s)",
            (entity_id, Jsonb({"status": {"after": status}}), at),
        )


def set_days(repo: Repository, entity_id, *days: date) -> None:
    with repo.conn.cursor() as cur:
        cur.execute("delete from public.event_occurrences where event_id = %s", (entity_id,))
        for day in days:
            cur.execute(
                "insert into public.event_occurrences (event_id, starts_on, ends_on) values (%s, %s, %s)",
                (entity_id, day, day),
            )


def at(day: date, hour: int = 5) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=JST)


def expire_30_days_after(repo: Repository, day: date) -> tuple[int, int]:
    return expire_events(repo, day + timedelta(days=30), at(day))


def test_an_ended_event_stays_on_the_site_for_30_days_so_people_who_search_for_it_do_not_land_on_a_404(repo):
    runner(repo).run(FakeAdapter(spec("t-ended", True, fetch_method="json"), [festival("ev-1", date(2036, 12, 20))]))
    e = entity(repo, "t-ended", "ev-1")
    assert e["status_text"] == "published"

    last_shown = date(2037, 1, 19)
    assert expire_events(repo, last_shown, at(last_shown)) == (0, 0)
    assert entity(repo, "t-ended", "ev-1")["status_text"] == "published"

    taken_off = date(2037, 1, 20)
    assert expire_events(repo, taken_off, at(taken_off)) == (1, 0)
    assert entity(repo, "t-ended", "ev-1")["status_text"] == "archived"
    assert status_history(repo, e["id"]) == [("system", "event ended", {"before": "published", "after": "archived"})]
    assert open_reviews(repo, e["id"]) == []


def test_an_event_taken_off_under_the_old_next_day_rule_comes_back_while_its_30_days_last(repo):
    runner(repo).run(FakeAdapter(spec("t-old", True, fetch_method="json"), [festival("ev-o", date(2036, 12, 20))]))
    expire_30_days_after(repo, date(2036, 12, 21))
    assert entity(repo, "t-old", "ev-o")["status_text"] == "archived"
    earlier = date(2036, 12, 27)
    assert expire_events(repo, earlier, at(earlier)) == (0, 1)
    assert entity(repo, "t-old", "ev-o")["status_text"] == "published"


def test_an_event_with_several_days_stays_until_its_last_day_has_passed(repo):
    days = (date(2036, 12, 10), date(2036, 12, 24))
    runner(repo).run(FakeAdapter(spec("t-multi", True, fetch_method="json"), [festival("ev-m", *days)]))
    assert expire_30_days_after(repo, date(2036, 12, 24)) == (0, 0)
    assert entity(repo, "t-multi", "ev-m")["status_text"] == "published"
    assert expire_30_days_after(repo, date(2036, 12, 25)) == (1, 0)
    assert entity(repo, "t-multi", "ev-m")["status_text"] == "archived"


def test_running_it_again_changes_nothing_and_records_nothing_more(repo):
    runner(repo).run(FakeAdapter(spec("t-twice", True, fetch_method="json"), [festival("ev-t", date(2036, 12, 20))]))
    e = entity(repo, "t-twice", "ev-t")
    expire_30_days_after(repo, date(2036, 12, 21))
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 0)
    assert len(status_history(repo, e["id"])) == 1


def test_a_stale_event_that_has_ended_is_taken_off_too_and_its_earlier_state_is_recorded(repo):
    runner(repo).run(FakeAdapter(spec("t-stale-ev", True, fetch_method="json"), [festival("ev-s", date(2036, 12, 20))]))
    e = entity(repo, "t-stale-ev", "ev-s")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'stale' where id = %s", (e["id"],))
    assert expire_30_days_after(repo, date(2036, 12, 21)) == (1, 0)
    assert status_history(repo, e["id"])[-1][2] == {"before": "stale", "after": "archived"}


def test_places_events_without_dates_and_events_waiting_for_a_human_are_left_alone(repo):
    source = spec("t-others", True, fetch_method="json")
    day = date(2036, 12, 20)
    runner(repo).run(FakeAdapter(source, [library(), festival("ev-none", day), festival("ev-wait", day)]))
    place = entity(repo, "t-others", "lib-1")
    undated = entity(repo, "t-others", "ev-none")
    waiting = entity(repo, "t-others", "ev-wait")
    set_days(repo, undated["id"])
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'pending_review' where id = %s", (waiting["id"],))

    assert expire_30_days_after(repo, date(2037, 1, 31)) == (0, 0)
    assert entity(repo, "t-others", "lib-1")["status_text"] == place["status_text"] == "published"
    assert entity(repo, "t-others", "ev-none")["status_text"] == "published"
    assert entity(repo, "t-others", "ev-wait")["status_text"] == "pending_review"


def test_an_event_taken_off_comes_back_in_its_earlier_state_when_it_gets_a_day_that_has_not_passed(repo):
    runner(repo).run(FakeAdapter(spec("t-back", True, fetch_method="json"), [festival("ev-b", date(2036, 12, 20))]))
    e = entity(repo, "t-back", "ev-b")
    expire_30_days_after(repo, date(2036, 12, 21))
    set_days(repo, e["id"], date(2037, 1, 10))

    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 1)
    assert entity(repo, "t-back", "ev-b")["status_text"] == "published"
    assert status_history(repo, e["id"])[-1] == (
        "system",
        "event has new dates",
        {"before": "archived", "after": "published"},
    )

    assert expire_30_days_after(repo, date(2037, 1, 11)) == (1, 0)
    assert entity(repo, "t-back", "ev-b")["status_text"] == "archived"


def test_an_event_a_human_took_off_does_not_come_back_when_it_gets_new_days(repo):
    runner(repo).run(FakeAdapter(spec("t-off", True, fetch_method="json"), [festival("ev-h", date(2036, 12, 20))]))
    e = entity(repo, "t-off", "ev-h")
    human_sets_status(repo, e["id"], "archived", at(date(2036, 12, 10)))
    set_days(repo, e["id"], date(2037, 1, 10))
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 0)
    assert entity(repo, "t-off", "ev-h")["status_text"] == "archived"


def test_an_event_a_human_took_off_after_it_came_off_by_itself_stays_off(repo):
    runner(repo).run(FakeAdapter(spec("t-again", True, fetch_method="json"), [festival("ev-a", date(2036, 12, 20))]))
    e = entity(repo, "t-again", "ev-a")
    expire_30_days_after(repo, date(2036, 12, 21))
    human_sets_status(repo, e["id"], "archived", at(date(2036, 12, 21), 12))
    set_days(repo, e["id"], date(2037, 1, 10))
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 0)
    assert entity(repo, "t-again", "ev-a")["status_text"] == "archived"


def test_an_ended_event_a_human_published_again_after_its_last_day_is_not_taken_off_again(repo):
    runner(repo).run(FakeAdapter(spec("t-keep", True, fetch_method="json"), [festival("ev-k", date(2036, 12, 20))]))
    e = entity(repo, "t-keep", "ev-k")
    expire_30_days_after(repo, date(2036, 12, 21))
    human_sets_status(repo, e["id"], "published", at(date(2036, 12, 21), 12))
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 0)
    assert entity(repo, "t-keep", "ev-k")["status_text"] == "published"


def test_an_admin_action_while_an_ended_event_is_still_shown_does_not_keep_it_on_the_site_forever(repo):
    runner(repo).run(FakeAdapter(spec("t-action", True, fetch_method="json"), [festival("ev-q", date(2036, 12, 20))]))
    e = entity(repo, "t-action", "ev-q")
    human_sets_status(repo, e["id"], "published", at(date(2036, 12, 25)))
    taken_off = date(2037, 1, 20)
    assert expire_events(repo, taken_off, at(taken_off)) == (1, 0)
    assert entity(repo, "t-action", "ev-q")["status_text"] == "archived"


def test_an_event_a_human_approved_before_its_last_day_is_still_taken_off_after_it(repo):
    runner(repo).run(FakeAdapter(spec("t-approved", True, fetch_method="json"), [festival("ev-p", date(2036, 12, 20))]))
    e = entity(repo, "t-approved", "ev-p")
    human_sets_status(repo, e["id"], "published", at(date(2036, 12, 20), 12))
    assert expire_30_days_after(repo, date(2036, 12, 21)) == (1, 0)
    assert entity(repo, "t-approved", "ev-p")["status_text"] == "archived"


def test_an_event_taken_off_comes_back_when_the_source_itself_gives_it_a_new_day(repo):
    r = runner(repo)
    source = spec("t-source-back", True, fetch_method="json")
    r.run(FakeAdapter(source, [festival("ev-r", date(2036, 12, 20))]))
    expire_30_days_after(repo, date(2036, 12, 21))
    assert entity(repo, "t-source-back", "ev-r")["status_text"] == "archived"

    r.run(FakeAdapter(source, [festival("ev-r", date(2037, 1, 10))], body=b"v2"))
    assert entity(repo, "t-source-back", "ev-r")["status_text"] == "archived"
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 1)
    assert entity(repo, "t-source-back", "ev-r")["status_text"] == "published"


def test_an_event_that_was_stale_when_it_came_off_comes_back_stale_and_keeps_its_notice_until_a_human_checks_it(repo):
    runner(repo).run(FakeAdapter(spec("t-sb", True, fetch_method="json"), [festival("ev-sb", date(2036, 12, 20))]))
    e = entity(repo, "t-sb", "ev-sb")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'stale' where id = %s", (e["id"],))
    expire_30_days_after(repo, date(2036, 12, 21))
    set_days(repo, e["id"], date(2037, 1, 10))
    assert expire_30_days_after(repo, date(2036, 12, 22)) == (0, 1)
    assert entity(repo, "t-sb", "ev-sb")["status_text"] == "stale"


def category_of(repo: Repository, entity_id) -> str | None:
    found = row(
        repo,
        "select g.slug from public.entities e left join public.categories g on g.id = e.category_id where e.id = %s",
        entity_id,
    )
    return found["slug"]


def test_events_without_a_category_get_one_from_their_name_and_the_change_is_recorded_as_a_rule(repo):
    source = spec("t-cat", True, fetch_method="json")
    runner(repo).run(FakeAdapter(source, [festival("ev-c", date(2036, 12, 20))]))
    e = entity(repo, "t-cat", "ev-c")
    assert category_of(repo, e["id"]) is None

    assert classify_events(repo) >= 1
    assert category_of(repo, e["id"]) == "festival"
    stored = entity(repo, "t-cat", "ev-c")
    assert stored["field_origins"]["category_slug"] == {"by": "rule"}
    revision = row(
        repo,
        "select actor::text as actor, reason, changes from public.entity_revisions"
        " where entity_id = %s and changes ? 'category_slug'",
        e["id"],
    )
    assert (revision["actor"], revision["reason"]) == ("rule", "classified by name")
    assert revision["changes"] == {"category_slug": {"before": None, "after": "festival"}}


def test_classifying_again_changes_nothing_and_leaves_events_that_have_a_category_and_places_alone(repo):
    source = spec("t-cat-again", True, fetch_method="json")
    runner(repo).run(FakeAdapter(source, [library(), festival("ev-d", date(2036, 12, 20))]))
    place = entity(repo, "t-cat-again", "lib-1")
    event = entity(repo, "t-cat-again", "ev-d")
    with repo.conn.cursor() as cur:
        cur.execute(
            "update public.entities set category_id = (select id from public.categories"
            " where kind = 'event' and slug = 'kids') where id = %s",
            (event["id"],),
        )
    classify_events(repo)
    assert category_of(repo, event["id"]) == "kids"
    assert category_of(repo, place["id"]) == "library"
    assert classify_events(repo) == 0


def test_a_category_taken_from_the_name_follows_the_audience_once_it_is_known_and_the_reason_is_recorded(repo):
    r = runner(repo)
    source = spec("t-cat-aud", True, fetch_method="json")
    event = festival("ev-a", date(2036, 12, 20))
    r.run(FakeAdapter(source, [event]))
    e = entity(repo, "t-cat-aud", "ev-a")
    classify_events(repo)
    r.run(FakeAdapter(source, [event.model_copy(update={"audiences": ["小学生とその保護者"]})], body=b"v2"))
    classify_events(repo)
    assert category_of(repo, e["id"]) == "kids"
    revision = row(
        repo,
        "select reason, changes from public.entity_revisions"
        " where entity_id = %s and changes -> 'category_slug' ->> 'after' = 'kids'",
        e["id"],
    )
    assert revision == {
        "reason": "classified by audience",
        "changes": {"category_slug": {"before": "festival", "after": "kids"}},
    }
    assert classify_events(repo) == 0
    r.run(FakeAdapter(source, [event.model_copy(update={"audiences": ["市民"]})], body=b"v3"))
    classify_events(repo)
    assert category_of(repo, e["id"]) == "festival"


def test_a_childrens_category_is_removed_when_neither_the_audience_nor_the_name_supports_it_any_more(repo):
    r = runner(repo)
    source = spec("t-cat-gone", True, fetch_method="json")
    event = festival("ev-n", date(2036, 12, 20)).model_copy(update={"name": "季節を味わう紅茶時間"})
    r.run(FakeAdapter(source, [event.model_copy(update={"audiences": ["小学生とその保護者"]})]))
    e = entity(repo, "t-cat-gone", "ev-n")
    classify_events(repo)
    assert category_of(repo, e["id"]) == "kids"
    r.run(FakeAdapter(source, [event.model_copy(update={"audiences": ["市民"]})], body=b"v2"))
    classify_events(repo)
    assert category_of(repo, e["id"]) is None
    assert classify_events(repo) == 0


def test_another_category_stays_when_the_name_no_longer_points_anywhere(repo):
    r = runner(repo)
    source = spec("t-cat-renamed", True, fetch_method="json")
    event = festival("ev-r", date(2036, 12, 20))
    r.run(FakeAdapter(source, [event]))
    classify_events(repo)
    r.run(FakeAdapter(source, [event.model_copy(update={"name": "冬の夜"})], body=b"v2"))
    classify_events(repo)
    assert category_of(repo, entity(repo, "t-cat-renamed", "ev-r")["id"]) == "festival"


def test_a_category_the_source_confirms_later_becomes_the_sources_and_no_longer_follows_the_audience(repo):
    r = runner(repo)
    source = spec("t-cat-confirm", True, fetch_method="json")
    event = festival("ev-s", date(2036, 12, 20)).model_copy(update={"audiences": ["小学生とその保護者"]})
    r.run(FakeAdapter(source, [event]))
    classify_events(repo)
    r.run(FakeAdapter(source, [event.model_copy(update={"category_slug": "kids"})], body=b"v2"))
    e = entity(repo, "t-cat-confirm", "ev-s")
    assert e["field_origins"]["category_slug"]["extraction_id"]
    open_to_all = event.model_copy(update={"category_slug": "kids", "audiences": ["どなたでも"]})
    r.run(FakeAdapter(source, [open_to_all], body=b"v3"))
    classify_events(repo)
    assert category_of(repo, e["id"]) == "kids"


def test_a_category_the_source_itself_gave_is_not_replaced_because_of_the_audience(repo):
    source = spec("t-cat-given", True, fetch_method="json")
    given = {"category_slug": "festival", "audiences": ["小学生とその保護者"]}
    runner(repo).run(FakeAdapter(source, [festival("ev-g", date(2036, 12, 20)).model_copy(update=given)]))
    classify_events(repo)
    assert category_of(repo, entity(repo, "t-cat-given", "ev-g")["id"]) == "festival"


def test_an_event_whose_name_points_nowhere_and_an_event_taken_off_the_site_stay_without_a_category(repo):
    source = spec("t-cat-none", True, fetch_method="json")
    plain = festival("ev-plain", date(2036, 12, 20)).model_copy(update={"name": "季節を味わう紅茶時間"})
    runner(repo).run(FakeAdapter(source, [plain, festival("ev-off", date(2036, 12, 20))]))
    off = entity(repo, "t-cat-none", "ev-off")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'archived' where id = %s", (off["id"],))
    classify_events(repo)
    assert category_of(repo, entity(repo, "t-cat-none", "ev-plain")["id"]) is None
    assert category_of(repo, off["id"]) is None


def test_a_category_given_by_the_rule_survives_the_next_run_of_a_source_that_gives_none(repo):
    r = runner(repo)
    source = spec("t-cat-keep", True, fetch_method="json")
    r.run(FakeAdapter(source, [festival("ev-k2", date(2036, 12, 20))]))
    e = entity(repo, "t-cat-keep", "ev-k2")
    classify_events(repo)
    changed = festival("ev-k2", date(2036, 12, 20)).model_copy(update={"venue_name": "別の会場"})
    r.run(FakeAdapter(source, [changed], body=b"v2"))
    assert category_of(repo, e["id"]) == "festival"


def test_an_event_whose_category_a_human_cleared_stays_without_one(repo):
    source = spec("t-cat-human", True, fetch_method="json")
    runner(repo).run(FakeAdapter(source, [festival("ev-hc", date(2036, 12, 20))]))
    e = entity(repo, "t-cat-human", "ev-hc")
    mark_human(repo, e["id"], "category_slug")
    classify_events(repo)
    assert category_of(repo, e["id"]) is None
    assert entity(repo, "t-cat-human", "ev-hc")["field_origins"]["category_slug"] == {"by": "human"}
    assert repo.set_event_category(str(e["id"]), "festival") is False


def test_an_event_waiting_for_a_human_gets_a_category_too_so_it_has_one_when_it_is_published(repo):
    source = spec("t-cat-wait", True, fetch_method="json")
    runner(repo).run(FakeAdapter(source, [festival("ev-w", date(2036, 12, 20))]))
    e = entity(repo, "t-cat-wait", "ev-w")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'pending_review' where id = %s", (e["id"],))
    classify_events(repo)
    assert category_of(repo, e["id"]) == "festival"


def test_a_place_keeps_its_category_when_its_source_later_gives_none(repo):
    r = runner(repo)
    source = spec("t-cat-place", True)
    r.run(FakeAdapter(source, [library()]))
    e = entity(repo, "t-cat-place", "lib-1")
    r.run(FakeAdapter(source, [library(category_slug=None, hours_text="10:00〜18:00")], body=b"v2"))
    assert category_of(repo, e["id"]) == "library"


def test_a_category_the_database_does_not_have_is_an_error_and_the_place_keeps_the_one_it_has(repo):
    adapter = FakeAdapter(spec("od", True), [library()])
    runner(repo).run(adapter)
    entity_id = entity(repo, "od", "lib-1")["id"]
    adapter.records, adapter.body = [library(category_slug="not-in-database")], b"v2"
    summary = runner(repo).run(adapter)
    assert summary.errors == 1
    assert category_of(repo, entity_id) == "library"


class FakePoints:
    def __init__(self, points):
        self.points = points

    def locate(self, address):
        return self.points.get(address)

    def covers(self, address):
        return address in self.points or address == HERE


HERE, THERE = "神奈川県横浜市中区大和町1-1", "神奈川県横浜市中区大和町9-1"
POINTS = FakePoints({HERE: (35.45, 139.64), THERE: (35.46, 139.65)})


def location_of(repo: Repository, entity_id):
    found = row(
        repo,
        "select extensions.st_y(location::extensions.geometry) as lat, extensions.st_x(location::extensions.geometry)"
        " as lng from public.places where entity_id = %s",
        entity_id,
    )
    return None if found["lat"] is None else (found["lat"], found["lng"])


def unlocated(**overrides) -> PlaceRecord:
    return library(latitude=None, longitude=None, **overrides)


def test_a_place_without_a_location_gets_the_point_of_its_address_marked_as_derived_and_keeps_it_on_later_runs(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-loc", True), [unlocated()]))
    e = entity(repo, "t-loc", "lib-1")
    assert locate_places(repo, POINTS) >= 1
    assert location_of(repo, e["id"]) == (35.45, 139.64)
    derived = {"by": "rule", "matched": "address"}
    origins = entity(repo, "t-loc", "lib-1")["field_origins"]
    assert (origins["latitude"], origins["longitude"]) == (derived, derived)
    assert locate_places(repo, POINTS) == 0
    summary = r.run(FakeAdapter(spec("t-loc", True), [unlocated(hours_text="9:00〜20:00")], body=b"v2"))
    assert summary.updated == 1
    assert location_of(repo, e["id"]) == (35.45, 139.64)
    assert "important_change" not in open_reviews(repo, e["id"])


def test_a_new_address_drops_the_derived_point_at_once_and_the_next_run_places_it_again(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-loc-move", True), [unlocated()]))
    e = entity(repo, "t-loc-move", "lib-1")
    locate_places(repo, POINTS)
    r.run(FakeAdapter(spec("t-loc-move", True), [unlocated(address=THERE)], body=b"v2"))
    assert location_of(repo, e["id"]) is None
    assert "latitude" not in entity(repo, "t-loc-move", "lib-1")["field_origins"]
    locate_places(repo, POINTS)
    assert location_of(repo, e["id"]) == (35.46, 139.65)


def test_a_point_from_the_source_replaces_the_derived_one_and_is_never_replaced_by_it(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-loc-own", True), [unlocated()]))
    e = entity(repo, "t-loc-own", "lib-1")
    locate_places(repo, POINTS)
    r.run(FakeAdapter(spec("t-loc-own", True), [library(latitude=35.4501, longitude=139.64)], body=b"v2"))
    assert location_of(repo, e["id"]) == (35.4501, 139.64)
    locate_places(repo, POINTS)
    assert location_of(repo, e["id"]) == (35.4501, 139.64)


def test_a_location_a_human_set_or_cleared_is_left_alone(repo):
    runner(repo).run(FakeAdapter(spec("t-loc-human", True), [unlocated()]))
    e = entity(repo, "t-loc-human", "lib-1")
    mark_human(repo, e["id"], "latitude", "longitude")
    locate_places(repo, POINTS)
    assert location_of(repo, e["id"]) is None


def test_a_derived_point_is_removed_when_newer_address_data_no_longer_has_the_lot(repo):
    runner(repo).run(FakeAdapter(spec("t-loc-gone", True), [unlocated()]))
    e = entity(repo, "t-loc-gone", "lib-1")
    locate_places(repo, POINTS)
    assert locate_places(repo, FakePoints({THERE: (35.46, 139.65)})) >= 1
    assert location_of(repo, e["id"]) is None


def test_a_derived_point_stays_when_the_address_data_does_not_cover_its_city(repo):
    runner(repo).run(FakeAdapter(spec("t-loc-city", True), [unlocated(address=THERE)]))
    e = entity(repo, "t-loc-city", "lib-1")
    locate_places(repo, POINTS)
    locate_places(repo, FakePoints({}))
    assert location_of(repo, e["id"]) == (35.46, 139.65)


def test_an_address_corrected_outside_the_pipeline_also_drops_the_point_of_the_old_address(repo):
    runner(repo).run(FakeAdapter(spec("t-loc-admin", True), [unlocated()]))
    e = entity(repo, "t-loc-admin", "lib-1")
    locate_places(repo, POINTS)
    with repo.conn.cursor() as cur:
        cur.execute("update public.places set hours_text = '10:00〜' where entity_id = %s", (e["id"],))
        assert location_of(repo, e["id"]) == (35.45, 139.64)
        cur.execute("update public.places set address = %s where entity_id = %s", (THERE, e["id"]))
    assert location_of(repo, e["id"]) is None
    locate_places(repo, POINTS)
    assert location_of(repo, e["id"]) == (35.46, 139.65)


def test_a_point_from_the_source_stays_when_only_the_address_is_corrected(repo):
    runner(repo).run(FakeAdapter(spec("t-loc-keep", True), [library()]))
    e = entity(repo, "t-loc-keep", "lib-1")
    with repo.conn.cursor() as cur:
        cur.execute("update public.places set address = %s where entity_id = %s", (THERE, e["id"]))
    assert location_of(repo, e["id"]) == (35.45, 139.64)


def test_places_with_a_derived_point_are_compared_by_address_since_the_point_can_be_too_far_off(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-loc-dup-a", True), [library(latitude=35.453, longitude=139.64, name="大和町ホール")]))
    r.run(FakeAdapter(spec("t-loc-dup-b", True), [unlocated(name="大和町ホール")]))
    with repo.conn.cursor() as cur:
        cur.execute("delete from public.duplicate_candidates")
    locate_places(repo, POINTS)
    scan_duplicates(repo)
    pair = [entity(repo, slug, "lib-1")["id"] for slug in ("t-loc-dup-a", "t-loc-dup-b")]
    found = row(
        repo,
        "select count(*) as n from public.duplicate_candidates where entity_a = any(%s) and entity_b = any(%s)",
        pair,
        pair,
    )
    assert found["n"] == 1


def test_an_event_already_linked_to_one_of_its_several_venues_is_unlinked_when_it_is_read_again(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-venues-place", True), [library(name="みどりのテストプール")]))
    place = entity(repo, "t-venues-place", "lib-1")
    several = "(1)別の会館 (2)みどりのテストプール"
    event = festival("ev-v", date(2036, 12, 20)).model_copy(
        update={"venue_name": several, "city_slug": "yokohama-naka"}
    )
    source = spec("t-venues", True, fetch_method="json")
    r.run(FakeAdapter(source, [event]))
    e = entity(repo, "t-venues", "ev-v")
    assert repo.link_event_place(str(e["id"]), str(place["id"]))
    r.run(FakeAdapter(source, [event], body=b"v2"))
    assert row(repo, "select place_id from public.events where entity_id = %s", e["id"])["place_id"] is None


def test_an_event_read_before_its_venue_was_registered_is_linked_later_without_reading_it_again(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall-event", False, fetch_method="json"), [lecture("みなと駅前会館 2階")]))
    assert venue_of(repo)["place"] is None
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    assert link_venues(repo) >= 1
    assert venue_of(repo) == {"place": "みなと駅前会館", "latitude": 35.45, "held_at": ["みなと駅前会館"]}
    assert link_venues(repo) == 0


@pytest.mark.parametrize("setup", ["human", "archived"])
def test_linking_later_leaves_alone_a_link_a_human_decided_on_and_events_no_longer_shown(repo, setup):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall-event", False, fetch_method="json"), [lecture("みなと駅前会館")]))
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    event = entity(repo, "t-hall-event", "ev-hall")
    with repo.conn.cursor() as cur:
        if setup == "human":
            cur.execute(
                "update public.entities set field_origins = field_origins || %s where id = %s",
                (Jsonb({"place_id": {"by": "human"}}), event["id"]),
            )
        else:
            cur.execute("update public.entities set status = 'archived' where id = %s", (event["id"],))
    link_venues(repo)
    assert venue_of(repo)["place"] is None


def admin_corrects_venue(repo: Repository, event_id, venue_name: str) -> None:
    with repo.conn.cursor() as cur:
        cur.execute("""select set_config('request.jwt.claims', '{"app_metadata": {"role": "admin"}}', true)""")
        cur.execute("select public.admin_update_entity(%s, %s)", (event_id, Jsonb({"venue_name": venue_name})))


@pytest.mark.parametrize(
    ("corrected_to", "place"), [("みなと海辺会館 1階", "みなと海辺会館"), ("だれも知らない会場", None)]
)
def test_a_venue_an_admin_corrected_moves_the_link_the_position_and_the_search_words_with_it(repo, corrected_to, place):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館")]))
    event = entity(repo, "t-hall-event", "ev-hall")
    admin_corrects_venue(repo, event["id"], corrected_to)
    assert link_venues(repo) >= 1
    moved = {"place": place, "latitude": 35.44 if place else None, "held_at": [place] if place else []}
    assert venue_of(repo) == moved

    r.run(FakeAdapter(source, [lecture("みなと駅前会館", fee_text="500円")], body=b"v2"))
    assert venue_of(repo) == moved
    found = row(repo, "select search_text from public.entities where id = %s", event["id"])["search_text"]
    assert corrected_to in found and "みなと駅前会館" not in found
    assert link_venues(repo) == 0


def test_an_event_leaves_a_place_taken_off_the_site_for_the_one_that_took_over_its_name(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    r.run(FakeAdapter(spec("t-hall-event", False, fetch_method="json"), [lecture("みなと駅前会館")]))
    old = entity(repo, "t-hall", "hall-a")
    with repo.conn.cursor() as cur:
        cur.execute("update public.entities set status = 'archived' where id = %s", (old["id"],))
    r.run(FakeAdapter(spec("t-hall-new", True), [library(external_key="new", name="みなと駅前会館", latitude=35.46)]))
    link_venues(repo)
    new = entity(repo, "t-hall-new", "new")
    event = entity(repo, "t-hall-event", "ev-hall")
    assert row(repo, "select place_id from public.events where entity_id = %s", event["id"])["place_id"] == new["id"]
    assert venue_of(repo)["latitude"] == 35.46


def test_a_link_stays_when_another_place_of_the_same_name_appears_since_nothing_says_the_event_moved(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    r.run(FakeAdapter(spec("t-hall-event", False, fetch_method="json"), [lecture("みなと駅前会館")]))
    r.run(FakeAdapter(spec("t-hall-new", True), [library(external_key="new", name="みなと駅前会館", latitude=35.46)]))
    link_venues(repo)
    assert venue_of(repo) == {"place": "みなと駅前会館", "latitude": 35.45, "held_at": ["みなと駅前会館"]}


def parade(**overrides) -> EventRecord:
    data = dict(
        external_key="parade",
        source_url="https://example.com/parade",
        name="令和9年新春消防パレード",
        city_slug="yokohama-nishi",
        occurrences=[Occurrence(starts_on=date(2027, 1, 9), ends_on=date(2027, 1, 9), start_time=time(9, 0))],
        venue_name="テスト運動公園",
        fee_text="無料",
        summary="消防車が行進します。",
    )
    return EventRecord(**(data | overrides))


def day(number: int, hour: int | None = 9) -> Occurrence:
    on = date(2027, 1, number)
    return Occurrence(starts_on=on, ends_on=on, start_time=None if hour is None else time(hour, 0))


def days_of(repo: Repository, entity_id) -> list[dict]:
    with repo.conn.cursor() as cur:
        cur.execute(
            "select starts_on, ends_on, days_known from public.event_occurrences where event_id = %s order by 1",
            (entity_id,),
        )
        return cur.fetchall()


def test_a_period_whose_days_are_not_known_is_saved_and_read_back_as_such_and_is_not_a_change_the_next_time(repo):
    r = runner(repo)
    source = spec("t-period", False, fetch_method="json")
    first, last = date(2027, 1, 9), date(2027, 3, 6)
    period = Occurrence(starts_on=first, ends_on=last, days_known=False)
    r.run(FakeAdapter(source, [parade(occurrences=[period])]))
    e = entity(repo, "t-period", "parade")
    assert days_of(repo, e["id"]) == [{"starts_on": first, "ends_on": last, "days_known": False}]
    assert repo.load_snapshot(str(e["id"]), "event")["occurrences"][0]["days_known"] is False
    again = r.run(FakeAdapter(source, [parade(occurrences=[period])], body=b"v2"))
    assert (again.updated, again.unchanged) == (0, 1)


def test_learning_that_an_event_is_held_on_every_day_of_its_period_is_a_change_and_is_recorded(repo):
    r = runner(repo)
    source = spec("t-period-known", False, fetch_method="json")
    first, last = date(2027, 1, 9), date(2027, 1, 11)
    r.run(FakeAdapter(source, [parade(occurrences=[Occurrence(starts_on=first, ends_on=last, days_known=False)])]))
    known = Occurrence(starts_on=first, ends_on=last)
    assert r.run(FakeAdapter(source, [parade(occurrences=[known])], body=b"v2")).updated == 1
    e = entity(repo, "t-period-known", "parade")
    assert days_of(repo, e["id"]) == [{"starts_on": first, "ends_on": last, "days_known": True}]
    changed = row(
        repo,
        "select changes -> 'occurrences' as days from public.entity_revisions"
        " where entity_id = %s and reason = 'source changed'",
        e["id"],
    )["days"]
    assert [changed[side][0]["days_known"] for side in ("before", "after")] == [False, True]


def test_an_event_known_only_to_be_in_a_city_is_linked_to_a_place_in_one_of_its_wards(repo):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館 2階", city_slug="yokohama")]))
    assert venue_of(repo)["place"] == "みなと駅前会館"


@pytest.mark.parametrize("city_slug", ["yokohama-nishi", "kawasaki", None])
def test_an_event_in_another_ward_another_city_or_nowhere_is_not_linked_to_a_place_of_that_name(repo, city_slug):
    r = runner(repo)
    r.run(FakeAdapter(spec("t-hall", True), two_halls()))
    source = spec("t-hall-event", False, fetch_method="json")
    r.run(FakeAdapter(source, [lecture("みなと駅前会館 2階", city_slug=city_slug)]))
    assert venue_of(repo)["place"] is None


def test_every_read_is_kept_with_the_words_it_was_taken_from(repo):
    record = parade(evidence={"venue_name": "会場 テスト運動公園"})
    runner(repo).run(FakeAdapter(spec("t-evidence", False), [record]))
    saved = row(
        repo,
        "select x.method::text as method, x.valid, x.evidence, x.output ->> 'venue_name' as venue"
        " from public.extractions x join public.source_documents d on d.id = x.document_id"
        " join public.sources s on s.id = d.source_id where s.slug = 't-evidence'",
    )
    assert saved == {
        "method": "rule",
        "valid": True,
        "evidence": {"venue_name": "会場 テスト運動公園"},
        "venue": "テスト運動公園",
    }


def finished_job(repo: Repository, slug: str, status: str, ago: timedelta) -> datetime:
    now = datetime.now(UTC)
    source_id = repo.upsert_source(spec(slug, True, fetch_interval=timedelta(days=7)))
    repo.conn.execute(
        "insert into public.ingestion_jobs (source_id, status, started_at) values (%s, %s, %s)",
        (source_id, status, now - ago),
    )
    return now


@pytest.mark.parametrize(
    ("status", "ago", "due"),
    [
        ("succeeded", timedelta(days=1), False),
        ("succeeded", timedelta(days=6, hours=1), False),
        ("succeeded", timedelta(days=6, hours=13), True),
        ("partial", timedelta(days=1), False),
        ("failed", timedelta(days=1), True),
    ],
)
def test_a_source_is_read_again_once_its_interval_is_over_and_the_next_day_only_when_the_last_read_failed_as_a_whole(
    repo, status, ago, due
):
    now = finished_job(repo, "t-weekly", status, ago)
    assert is_due(repo, FakeAdapter(spec("t-weekly", True, fetch_interval=timedelta(days=7)), []), now) is due


def test_a_source_never_read_is_due(repo):
    assert is_due(repo, FakeAdapter(spec("t-never", True), []), datetime.now(UTC)) is True


def test_old_reads_that_changed_nothing_are_dropped_but_the_newest_and_the_ones_facts_come_from_stay(repo):
    r = replace(runner(repo), now=Clock())
    adapter = FakeAdapter(spec("t-prune", True), [library(external_key="p")])
    for _ in range(4):
        r.run(adapter)

    def reads() -> list[bool]:
        found = repo._all(
            "select d.changed from public.source_documents d join public.sources s on s.id = d.source_id"
            " where s.slug = 't-prune' order by d.fetched_at"
        )
        return [read["changed"] for read in found]

    assert reads() == [True, False, False, False]
    assert prune_documents(repo, datetime(2026, 12, 20, tzinfo=UTC)) == 0
    prune_documents(repo, datetime(2027, 2, 1, tzinfo=UTC))
    assert reads() == [True, False]
    assert r.run(adapter).unchanged == 0
    assert entity(repo, "t-prune", "p")["status_text"] == "published"


@dataclass
class SomePagesFail(EventPagesAdapter):
    failures: tuple[FetchFailure, ...] = ()

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        return FetchedDocuments(super().fetch(fetcher), self.failures)


def test_a_page_that_fails_every_day_does_not_keep_withdrawn_events_on_the_site_and_loses_nothing_itself(repo):
    r = replace(runner(repo), now=RealClock())
    urls = tuple(f"https://example.com/e/{n}.html" for n in (1, 2, 3))
    events = [upcoming_event(external_key=url, source_url=url, name=f"行事{url[-6]}") for url in urls]
    adapter = SomePagesFail(spec("t-one-page", False), events, alive=urls)
    r.run(adapter)
    broken = FetchFailure(urls[1], "timeout", one_page=True)
    for _ in range(3):
        assert r.run(replace(adapter, alive=urls[:1], failures=(broken,))).status == "partial"
    states = [entity(repo, "t-one-page", url)["status_text"] for url in urls]
    assert states == ["published", "published", "stale"]


def test_nothing_goes_missing_on_a_day_when_the_list_itself_was_not_read_to_the_end(repo):
    r = replace(runner(repo), now=RealClock())
    urls = tuple(f"https://example.com/e/{n}.html" for n in (1, 2))
    events = [upcoming_event(external_key=url, source_url=url, name=f"行事{url[-6]}") for url in urls]
    adapter = SomePagesFail(spec("t-list", False), events, alive=urls)
    r.run(adapter)
    for _ in range(3):
        r.run(replace(adapter, alive=urls[:1], failures=(FetchFailure("https://example.com/list?pos=20", "timeout"),)))
    assert entity(repo, "t-list", urls[1])["status_text"] == "published"


def test_a_position_given_with_more_digits_than_the_database_returns_is_not_a_change(repo):
    r = replace(runner(repo), now=RealClock())
    here = upcoming_event(latitude=35.53457909999999, longitude=139.69084140000001)
    adapter = FakeAdapter(spec("t-digits", True), [here])
    r.run(adapter)
    again = r.run(replace(adapter, body=b"v2"))
    assert (again.updated, again.unchanged) == (0, 1)


def test_a_day_of_a_series_that_has_passed_is_not_a_change_but_a_new_day_is(repo):
    r = replace(runner(repo), now=RealClock(), today=lambda: date(2027, 1, 10))
    days = [Occurrence(starts_on=date(2027, 1, n), ends_on=date(2027, 1, n)) for n in (9, 16, 23)]
    adapter = FakeAdapter(spec("t-series", True), [upcoming_event(occurrences=days)])
    r.run(adapter)
    later = r.run(replace(adapter, body=b"v2", records=[upcoming_event(occurrences=days[1:])]))
    assert (later.updated, later.unchanged) == (0, 1)
    assert r.run(replace(adapter, body=b"v3", records=[upcoming_event(occurrences=days[2:])])).updated == 1


def test_an_event_is_found_by_the_name_of_its_ward_even_when_it_has_no_address(repo):
    r = replace(runner(repo), now=RealClock())
    r.run(FakeAdapter(spec("t-ward", True), [upcoming_event(city_slug="yokohama-naka")]))
    assert "横浜市中区" in entity(repo, "t-ward", "https://example.com/e/1.html")["search_text"]
