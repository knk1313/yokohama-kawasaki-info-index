from datetime import date, time

import pytest
from pydantic import ValidationError

from info_pipeline.records import EventRecord, Occurrence, PlaceRecord, in_region


def place(**overrides):
    data = {
        "kind": "facility",
        "external_key": "k1",
        "source_url": "https://example.com/a",
        "name": "中央図書館",
        "city_slug": "yokohama-nishi",
        "address": "神奈川県横浜市西区老松町1",
    }
    data.update(overrides)
    return PlaceRecord(**data)


def test_blank_strings_become_null_instead_of_empty_values():
    record = place(summary="   ", fee_text="")
    assert record.summary is None
    assert record.fee_text is None


def test_rejects_unknown_fields_so_extractors_cannot_smuggle_values():
    with pytest.raises(ValidationError):
        place(phone="045-000-0000")


def test_rejects_a_location_outside_the_target_region():
    with pytest.raises(ValidationError):
        place(latitude=11641.4, longitude=-1988.43)


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (35.3120, 139.6370),
        (35.4660, 139.4650),
        (35.6130, 139.4500),
        (35.6440, 139.5300),
        (35.5080, 139.7900),
    ],
    ids=["south of Kanazawa", "west of Seya", "west of Asao", "north of Tama", "Ukishima in Kawasaki"],
)
def test_the_region_reaches_the_outermost_corners_of_the_two_cities(latitude, longitude):
    assert in_region(latitude, longitude)
    assert place(latitude=latitude, longitude=longitude).latitude == latitude


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [(35.2813, 139.6720), (35.6896, 139.7006), (35.3390, 139.4300), (35.4657, 139.8900), (36.0826, 140.1112)],
    ids=["Yokosuka", "Shinjuku", "Fujisawa", "Kisarazu", "Ibaraki"],
)
def test_a_point_in_a_neighbouring_city_well_outside_the_two_is_refused_because_it_is_a_mistake(latitude, longitude):
    assert not in_region(latitude, longitude)
    with pytest.raises(ValidationError):
        place(latitude=latitude, longitude=longitude)


def test_an_occurrence_says_that_its_days_are_known_unless_its_source_only_gives_a_period():
    period = {"starts_on": date(2027, 1, 9), "ends_on": date(2027, 3, 6)}
    assert Occurrence(**period).days_known is True
    assert Occurrence(**period, days_known=False) != Occurrence(**period)


def test_a_workspace_is_not_a_kind_of_place():
    with pytest.raises(ValidationError):
        place(kind="workspace")


def test_rejects_a_latitude_without_a_longitude():
    with pytest.raises(ValidationError):
        place(latitude=35.45)


def test_rejects_unknown_amenities():
    with pytest.raises(ValidationError):
        place(amenities={"sauna": "yes"})


def test_place_requires_city_and_address_for_publication():
    assert place(address=None, city_slug=None).missing_required() == ["city_slug", "address"]
    assert place().missing_required() == []


def test_event_without_dates_is_missing_required_occurrences():
    record = EventRecord(
        external_key="e", source_url="https://example.com/e", name="祭り", city_slug="kawasaki-nakahara"
    )
    assert record.missing_required() == ["occurrences"]


def test_occurrence_cannot_end_before_it_starts():
    with pytest.raises(ValidationError):
        Occurrence(starts_on=date(2026, 12, 2), ends_on=date(2026, 12, 1))


def test_a_day_given_twice_is_kept_once_and_the_days_stand_in_the_order_they_are_saved_in():
    def on(day: int, start: time | None = None, end: time | None = None) -> Occurrence:
        return Occurrence(starts_on=date(2027, 1, day), ends_on=date(2027, 1, day), start_time=start, end_time=end)

    ten, noon = time(10, 0), time(12, 0)
    record = EventRecord(
        external_key="e",
        source_url="u",
        name="祭り",
        occurrences=[on(16), on(9), on(9, ten, noon), on(9), on(9, ten), on(9, time(9, 0))],
    )
    assert record.occurrences == [on(9, time(9, 0)), on(9, ten, noon), on(9), on(16)]
