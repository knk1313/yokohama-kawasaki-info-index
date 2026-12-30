from datetime import date

from info_pipeline.reconcile import (
    compare,
    needs_human,
    origin_label,
    plan_update,
    review_reasons_for_new,
    snapshot,
    stated,
)
from info_pipeline.records import EventRecord, PlaceRecord

TODAY = date(2099, 1, 17)


def test_unchanged_values_produce_no_changes():
    plan = plan_update({"name": "A", "address": "x"}, {"name": "A", "address": "x"}, {})
    assert plan.unchanged
    assert not plan.important


def test_source_changes_overwrite_machine_values():
    plan = plan_update(
        {"hours_text": "9:00〜17:00"}, {"hours_text": "9:00〜18:00"}, {"hours_text": {"by": "open_data"}}
    )
    assert plan.updates == {"hours_text": "9:00〜18:00"}
    assert not plan.important


def test_human_values_are_never_overwritten_and_become_conflicts():
    plan = plan_update({"fee_text": "無料"}, {"fee_text": "500円"}, {"fee_text": {"by": "human"}})
    assert plan.updates == {}
    assert [c.field for c in plan.human_conflicts] == ["fee_text"]
    assert plan.important


def test_date_and_place_changes_are_important():
    plan = plan_update(
        {"occurrences": [{"starts_on": "2026-12-20"}]}, {"occurrences": [{"starts_on": "2026-12-27"}]}, {}
    )
    assert plan.important


def test_new_open_data_records_publish_without_review():
    record = PlaceRecord(
        kind="facility",
        external_key="a",
        source_url="u",
        name="図書館",
        city_slug="yokohama-naka",
        address="横浜市中区1",
    )
    assert review_reasons_for_new(record, open_data=True) == []


def test_new_site_records_always_wait_for_review():
    record = EventRecord(external_key="e", source_url="u", name="祭り", city_slug="kawasaki-nakahara")
    assert review_reasons_for_new(record, open_data=False) == ["missing_required", "new"]


def test_origin_labels_distinguish_open_data_from_what_a_rule_read_on_a_site():
    assert origin_label(open_data=True) == "open_data"
    assert origin_label(open_data=False) == "rule"


def test_an_incoming_empty_summary_never_erases_an_existing_summary():
    plan = plan_update({"summary": "作家56人が出品する美術展です。"}, {"summary": None}, {})
    assert plan.unchanged
    assert plan.updates == {}


def test_a_changed_summary_updates_the_entity_without_being_an_important_change():
    plan = plan_update({"summary": "古い概要"}, {"summary": "新しい概要"}, {})
    assert plan.updates == {"summary": "新しい概要"}
    assert not plan.important


def test_a_summary_written_by_a_human_is_kept_and_reported_as_a_conflict():
    plan = plan_update({"summary": "手で直した概要"}, {"summary": "情報源の概要"}, {"summary": {"by": "human"}})
    assert plan.updates == {}
    assert [c.field for c in plan.human_conflicts] == ["summary"]


def test_an_incoming_empty_audience_list_never_erases_existing_audiences():
    plan = plan_update({"audiences": ["市民"]}, {"audiences": []}, {})
    assert plan.unchanged
    assert plan.updates == {}


def test_new_audiences_replace_the_existing_ones():
    plan = plan_update({"audiences": ["市民"]}, {"audiences": ["小学生"]}, {})
    assert plan.updates == {"audiences": ["小学生"]}


def test_a_value_the_page_simply_no_longer_states_is_not_kept():
    plan = plan_update({"venue_name": "市民会館"}, {"venue_name": None}, {})
    assert plan.updates == {"venue_name": None}


def test_only_missing_required_values_need_a_human_while_other_reasons_are_approved_automatically():
    assert not needs_human(["new", "stale", "important_change"])
    assert needs_human(["new", "missing_required"])
    assert not needs_human([])


def test_a_day_when_the_page_could_not_be_read_says_nothing_about_a_venue_the_page_may_have_given():
    event = dict(external_key="e", source_url="u", name="祭り", city_slug="kawasaki-nakahara", official_url="u")
    assert "venue_name" not in stated(EventRecord(**event, flags=["page_unread"]))
    from_the_calendar = stated(EventRecord(**event, venue_name="公民館", flags=["page_unread"]))
    assert from_the_calendar["venue_name"] == "公民館"


def test_a_day_the_page_was_not_read_counts_as_checked_only_when_nothing_shown_came_from_the_page():
    record = EventRecord(external_key="e", source_url="u", name="祭り", city_slug="kawasaki", flags=["page_unread"])
    shown = snapshot(record)
    assert compare(record, shown, {}, TODAY).checked
    read = {"by": "rule", "extraction_id": "x1"}
    for name, value in {
        "fee_text": "500円",
        "is_free": False,
        "audiences": ["親子"],
        "category_slug": "kids",
        "venue_name": "公民館",
        "official_url": "https://example.com/",
    }.items():
        assert not compare(record, shown | {name: value}, {name: read}, TODAY).checked, name
    assert compare(record, shown | {"category_slug": "kids"}, {"category_slug": {"by": "rule"}}, TODAY).checked


def sessions_of(*sessions: tuple[str, str | None], flags: list[str]) -> EventRecord:
    occurrences = [{"starts_on": day, "ends_on": day, "start_time": start} for day, start in sessions]
    return EventRecord(external_key="e", source_url="u", name="講座", occurrences=occurrences, flags=flags)


HOURS_UNREAD_DAY = ["page_unread", "hours_unread"]


def kept_hours(shown: EventRecord, incoming: EventRecord) -> bool:
    found = compare(incoming, snapshot(shown), {}, TODAY)
    assert found.checked is False or "occurrences" in found.plan.updates
    return "occurrences" not in found.plan.updates


def test_hours_that_come_from_a_page_are_kept_and_not_counted_as_checked_on_a_day_that_page_was_not_read():
    timed = sessions_of(("2099-01-24", "10:00"), ("2099-01-24", "13:00"), flags=[])
    assert kept_hours(timed, sessions_of(("2099-01-24", None), flags=HOURS_UNREAD_DAY))


def test_hours_the_list_no_longer_gives_are_removed_even_on_a_day_the_page_was_not_read():
    timed = sessions_of(("2099-01-24", "10:00"), flags=[])
    assert not kept_hours(timed, sessions_of(("2099-01-24", None), flags=["page_unread"]))


def test_hours_are_replaced_when_the_page_was_read_or_the_day_moved_or_the_list_gives_other_hours():
    timed = sessions_of(("2099-01-24", "10:00"), flags=[])
    for incoming in (
        sessions_of(("2099-01-24", None), flags=["page_read"]),
        sessions_of(("2099-01-25", None), flags=HOURS_UNREAD_DAY),
        sessions_of(("2099-01-24", "11:00"), flags=HOURS_UNREAD_DAY),
    ):
        assert not kept_hours(timed, incoming)


def test_the_hours_of_the_days_ahead_are_kept_after_an_earlier_day_has_passed_but_today_is_not_past():
    ahead = sessions_of(("2099-01-17", None), ("2099-01-22", None), flags=HOURS_UNREAD_DAY)
    timed = sessions_of(("2099-01-16", "10:30"), ("2099-01-17", "10:30"), ("2099-01-22", "10:30"), flags=[])
    assert kept_hours(timed, ahead)
    assert not kept_hours(timed, sessions_of(("2099-01-22", None), flags=HOURS_UNREAD_DAY))
    only_the_past_timed = sessions_of(("2099-01-16", "10:30"), ("2099-01-22", None), flags=[])
    same_days = compare(
        sessions_of(("2099-01-22", None), flags=HOURS_UNREAD_DAY), snapshot(only_the_past_timed), {}, TODAY
    )
    assert same_days.checked and same_days.plan.unchanged


def test_a_day_ahead_that_the_list_cancels_or_adds_is_not_hidden_by_keeping_the_old_hours():
    timed = sessions_of(("2099-01-22", "10:30"), ("2099-01-29", "10:30"), flags=[])
    for days in (["2099-01-29"], ["2099-01-22"], ["2099-01-22", "2099-01-29", "2099-02-05"]):
        assert not kept_hours(timed, sessions_of(*((day, None) for day in days), flags=HOURS_UNREAD_DAY)), days


def test_a_page_that_was_read_and_names_no_venue_any_more_takes_the_venue_away():
    read = stated(EventRecord(external_key="e", source_url="u", name="祭り", city_slug="kawasaki", flags=["page_read"]))
    assert read["venue_name"] is None
