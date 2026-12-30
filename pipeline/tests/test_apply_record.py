from datetime import UTC, date, datetime, time
from unittest.mock import create_autospec

from info_pipeline.db import ExistingEntity, Repository
from info_pipeline.http import PoliteFetcher
from info_pipeline.reconcile import snapshot
from info_pipeline.records import EventRecord, Occurrence
from info_pipeline.runner import Runner, RunSummary
from info_pipeline.storage import RawStore

NOW = datetime(2026, 12, 25, 5, 0, tzinfo=UTC)
READ = {"by": "rule", "extraction_id": "x1"}


def on(day: date, start: time | None = time(10)) -> Occurrence:
    return Occurrence(starts_on=day, ends_on=day, start_time=start)


def event(**changes) -> EventRecord:
    data = {
        "external_key": "https://example.com/e/1.html",
        "source_url": "https://example.com/e/1.html",
        "name": "新春書き初め大会",
        "city_slug": "kawasaki-nakahara",
        "occurrences": [on(date(2027, 1, 10))],
        "event_status": "scheduled",
        "venue_name": "中原市民館",
        "fee_text": "無料",
        "is_free": True,
    }
    return EventRecord(**(data | changes))


PAID = {"fee_text": "500円", "is_free": False}


def apply(record: EventRecord, corrected: dict | None = None, published: dict | None = None) -> Repository:
    repo = create_autospec(Repository, instance=True)
    corrected = corrected or {}
    repo.find_by_source.return_value = ExistingEntity(
        id="e1",
        kind="event",
        status="published",
        field_origins={name: READ for name in published or {}} | {name: {"by": "human"} for name in corrected},
        snapshot=snapshot(event()) | (published or {}) | corrected,
    )
    repo.city_places.return_value = []
    runner = Runner(repo=repo, fetcher=create_autospec(PoliteFetcher), store=create_autospec(RawStore), now=lambda: NOW)
    runner.apply_record(record, "s1", "d1", "j1", False, RunSummary(source="kawasaki-events"))
    return repo


def updated(repo: Repository) -> dict:
    return repo.update_entity.call_args.args[2] if repo.update_entity.called else {}


def test_an_event_read_the_same_as_before_is_checked_today_and_nothing_is_written_to_it():
    repo = apply(event())
    assert updated(repo) == {}
    assert repo.touch_fetched.call_args.kwargs["verified"] is True
    repo.open_review.assert_not_called()


def test_an_event_that_takes_over_a_new_value_is_checked_today_only_when_everything_else_was_checked_too():
    def checked(record: EventRecord, **given) -> bool:
        return apply(record, **given).update_entity.call_args.kwargs["verified"]

    assert checked(event(**PAID)) is True
    assert checked(event(**PAID), corrected={"venue_name": "高津市民館"}) is False
    assert checked(event(flags=["page_unread"], venue_name="高津市民館")) is False


def test_a_read_that_changes_nothing_because_a_part_was_unread_is_not_a_check():
    assert apply(event(flags=["page_unread"])).touch_fetched.call_args.kwargs["verified"] is False


def test_hours_of_the_days_ahead_stay_and_are_not_a_check_when_their_page_was_not_read_after_a_day_has_passed():
    def held_on(day: str) -> dict:
        return {"starts_on": day, "ends_on": day, "start_time": "10:00:00", "end_time": None, "days_known": True}

    unread = [on(date(2099, 1, 10), None)]
    shown = {"occurrences": [held_on("2020-01-10"), held_on("2099-01-10")]}
    repo = apply(event(occurrences=unread, flags=["page_unread", "hours_unread"]), published=shown)
    assert (updated(repo), repo.touch_fetched.call_args.kwargs["verified"]) == ({}, False)
    assert "occurrences" in updated(apply(event(occurrences=unread, flags=["page_unread"]), published=shown))


def test_a_summary_or_an_audience_kept_from_an_older_read_is_not_a_check_but_one_added_by_hand_does_not_matter():
    for kept in ({"summary": "前の版の概要"}, {"audiences": ["親子"]}):
        assert apply(event(), published=kept).touch_fetched.call_args.kwargs["verified"] is False, kept
        assert apply(event(), corrected=kept).touch_fetched.call_args.kwargs["verified"] is True, kept


def test_dates_the_source_no_longer_states_are_removed():
    assert updated(apply(event(occurrences=[]))) == {"occurrences": []}


def test_learning_that_the_days_within_a_period_are_not_known_replaces_the_period_that_said_every_day():
    period = Occurrence(starts_on=date(2027, 1, 10), ends_on=date(2027, 3, 7))
    unknown = period.model_copy(update={"days_known": False})
    repo = apply(event(occurrences=[unknown]), published=snapshot(event(occurrences=[period])))
    assert [day["days_known"] for day in updated(repo)["occurrences"]] == [False]


def test_a_venue_an_admin_corrected_is_the_one_searched_and_linked_when_another_fact_changes():
    repo = apply(event(**PAID), corrected={"venue_name": "高津市民館"})
    assert updated(repo) == PAID
    assert repo.update_entity.call_args.args[1].venue_name == "高津市民館"


def test_an_event_moves_to_the_ward_its_source_newly_names_and_is_linked_among_the_places_there():
    moved = {"address": "神奈川県川崎市高津区溝口1-4-1", "city_slug": "kawasaki-takatsu"}
    repo = apply(event(**moved))
    assert updated(repo) == moved
    repo.city_places.assert_called_once_with("kawasaki-takatsu")


def test_a_ward_an_admin_chose_is_not_changed_by_the_source():
    moved = {"address": "神奈川県川崎市高津区溝口1-4-1", "city_slug": "kawasaki-takatsu"}
    assert updated(apply(event(**moved), corrected={"city_slug": "kawasaki"})) == {"address": moved["address"]}


def test_a_venue_only_the_page_gives_stays_searched_and_linked_on_a_day_the_page_was_not_read():
    repo = apply(event(occurrences=[], venue_name=None, flags=["page_unread"]))
    assert updated(repo) == {"occurrences": []}
    assert repo.update_entity.call_args.args[1].venue_name == "中原市民館"
    repo.unlink_event_place.assert_not_called()


def test_a_venue_a_read_page_no_longer_names_is_removed_together_with_its_link():
    repo = apply(event(venue_name=None, flags=["page_read"]))
    assert updated(repo) == {"venue_name": None}
    repo.unlink_event_place.assert_called_once_with("e1")
