import json
import re
from datetime import UTC, date, datetime, time
from urllib.parse import urlsplit

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.event_picks import event_picks, parse_picks
from info_pipeline.area import AREAS, area_ids, load_area
from info_pipeline.event_categories import RULES
from info_pipeline.registry import ADAPTERS, adapters_of
from info_pipeline.source_check import check_source
from tests.other_areas import FLAT_FACTS, save

PICKED = ADAPTERS["event-picks"]
CATEGORIES = {slug for slug, _ in RULES} | {"other"}
SOURCES_WE_MAY_NOT_USE = (
    "welcome.city.yokohama.jp",
    "kanagawa-kankou.or.jp",
    "yokohama-artnavi.jp",
    "peatix.com",
    "connpass.com",
)
AFTER_THE_SEASON = date(2027, 3, 1)


def entry(**overrides) -> dict:
    data = {
        "key": "example-2027",
        "checked_at": "2026-12-28T09:00:00+09:00",
        "name": "テスト出初式",
        "city_slug": "yokohama-naka",
        "category_slug": "community",
        "summary": "消防団による新年の式です。",
        "occurrences": [{"starts_on": "2027-01-09", "start_time": "09:00"}],
        "official_url": "https://example.com/dezome.html",
        "evidence": {"name": "テスト出初式", "occurrences": "1月9日(土)午前9時", "year": "令和9年"},
    }
    return data | overrides


def body(*entries: dict) -> bytes:
    return json.dumps(list(entries), ensure_ascii=False).encode()


def read(adapter, today: date):
    return [record for document in adapter.fetch(None) for record in adapter.extract(document, ExtractContext(today))]


def picked(key: str):
    [record] = [record for record in read(PICKED, date(2027, 1, 1)) if record.external_key == key]
    return record


def sessions(record) -> list[tuple[date, time | None, time | None]]:
    assert all(held.starts_on == held.ends_on for held in record.occurrences)
    return [(held.starts_on, held.start_time, held.end_time) for held in record.occurrences]


def wards_in(sentence: str) -> list[str]:
    return re.findall(r"[^\s、は回]+?区", sentence)


def test_links_the_official_page_and_carries_the_time_it_was_looked_at_not_the_time_of_the_import():
    [record] = parse_picks(body(entry()))
    assert record.source_url == record.official_url == "https://example.com/dezome.html"
    assert record.verified_at == datetime(2026, 12, 28, 0, 0, tzinfo=UTC)


def test_a_session_without_a_last_day_lasts_one_day():
    [record] = parse_picks(body(entry()))
    assert record.occurrences[0].ends_on == date(2027, 1, 9)


@pytest.mark.parametrize(
    "missing",
    ["checked_at", "official_url", "evidence", "city_slug", "category_slug", "summary", "occurrences"],
)
def test_refuses_an_entry_without_what_is_needed_to_trace_or_publish_it(missing):
    data = entry()
    del data[missing]
    with pytest.raises((KeyError, ValueError)):
        parse_picks(body(data))


@pytest.mark.parametrize("quote", ["name", "occurrences", "year"])
def test_refuses_an_entry_without_the_words_that_prove_the_name_the_day_and_the_year(quote):
    data = entry()
    del data["evidence"][quote]
    with pytest.raises(ValueError, match="example-2027"):
        parse_picks(body(data))


def test_refuses_an_entry_that_says_who_may_attend_without_the_words_that_prove_it():
    data = entry(audiences=["市内に住む人"])
    with pytest.raises(ValueError, match="example-2027"):
        parse_picks(body(data))
    data["evidence"]["audiences"] = "市内にお住まいの方"
    assert parse_picks(body(data))[0].audiences == ["市内に住む人"]


def test_refuses_a_misspelled_field_instead_of_dropping_the_fact_silently():
    with pytest.raises(ValueError):
        parse_picks(body(entry(venue="市役所")))


def test_refuses_two_entries_with_the_same_key_since_one_would_overwrite_the_other():
    with pytest.raises(ValueError, match="key"):
        parse_picks(body(entry(), entry()))


def test_refuses_a_time_of_checking_that_has_not_come_yet():
    with pytest.raises(ValueError, match="checked_at"):
        parse_picks(body(entry()), now=datetime(2026, 12, 27, tzinfo=UTC))


def test_an_event_can_be_marked_as_cancelled_by_hand_since_a_change_on_the_official_page_is_not_read():
    [record] = parse_picks(body(entry(event_status="cancelled")))
    assert record.event_status == "cancelled"
    assert parse_picks(body(entry()))[0].event_status == "scheduled"


def test_reads_the_folder_of_its_own_area_one_document_per_file_so_that_a_new_season_does_not_read_the_others_again(
    monkeypatch, tmp_path
):
    save("lakeside", FLAT_FACTS, tmp_path)
    monkeypatch.setattr("info_pipeline.area.AREAS", tmp_path)
    folder = tmp_path / "lakeside" / "events"
    folder.mkdir()
    (folder / "2027-01.json").write_bytes(body(entry()))
    (folder / "2027-04.json").write_bytes(body(entry(key="spring-2027")))
    load_area.cache_clear()
    documents = event_picks("lakeside").fetch(None)
    load_area.cache_clear()
    assert [document.url for document in documents] == [
        "https://lakeside.example/events#2027-01",
        "https://lakeside.example/events#2027-04",
    ]


def test_a_missing_folder_is_an_error_since_an_empty_read_would_look_like_every_event_was_withdrawn(tmp_path):
    with pytest.raises(FileNotFoundError):
        event_picks("yokohama-kawasaki", folder=tmp_path / "events").fetch(None)


def test_an_event_that_is_over_is_still_read_so_that_the_check_of_the_sources_does_not_fail_after_the_season():
    keys = {record.external_key for record in read(PICKED, AFTER_THE_SEASON)}
    assert keys == {record.external_key for record in read(PICKED, date(2027, 1, 1))}
    assert check_source(PICKED, None, AFTER_THE_SEASON)[0] is True


def test_is_a_hand_checked_source_that_may_be_used_and_shows_only_facts_and_a_link():
    spec = PICKED.spec
    assert (spec.fetch_method, spec.open_data, spec.commercial_use, spec.permission_required) == (
        "manual",
        False,
        "allowed",
        False,
    )


@pytest.mark.parametrize("area_id", area_ids())
def test_an_area_with_picked_events_reads_them_and_one_without_does_not(area_id):
    assert ("event-picks" in adapters_of(area_id)) == (AREAS / area_id / "events").is_dir()


def test_keys_are_unique_across_the_files():
    keys = [record.external_key for record in read(PICKED, date(2027, 1, 1))]
    assert len(keys) == len(set(keys)) >= 1


def test_every_entry_is_in_a_ward_of_the_area_at_an_address_of_that_ward_and_in_a_known_category():
    wards = {ward.slug: city.name + ward.name for city in load_area("yokohama-kawasaki").cities for ward in city.wards}
    for record in read(PICKED, date(2027, 1, 1)):
        assert record.city_slug in wards, record.external_key
        assert record.address.startswith(wards[record.city_slug]), record.external_key
        assert record.category_slug in CATEGORIES, record.external_key


def test_no_entry_rests_on_a_site_whose_terms_do_not_allow_it():
    for record in read(PICKED, date(2027, 1, 1)):
        url = urlsplit(record.official_url)
        assert url.scheme == "https", record.external_key
        assert not any(url.hostname == site or url.hostname.endswith(f".{site}") for site in SOURCES_WE_MAY_NOT_USE)


def test_summaries_are_short_sentences_that_do_not_say_what_is_unknown():
    for record in read(PICKED, date(2027, 1, 1)):
        assert all(len(sentence) <= 90 for sentence in record.summary.split("。")), record.external_key
        assert not any(word in record.summary for word in ("不明", "記載がありません", "記載なし")), record.external_key


def test_every_summary_that_says_what_happens_in_the_rain_or_when_it_is_stormy_has_the_words_it_rests_on():
    for record in read(PICKED, date(2027, 1, 1)):
        if re.search("雨|荒天", record.summary):
            assert re.search("雨|荒天", record.evidence.get("summary", "")), record.external_key


def test_the_ceremony_of_yokohama_has_two_sessions_and_names_the_wards_of_each_since_nobody_may_choose_freely():
    ceremony = picked("yokohama-hatachi-2027")
    day = date(2027, 1, 11)
    assert sessions(ceremony) == [(day, time(10, 30), time(11, 15)), (day, time(14, 30), time(15, 15))]
    first, second = (
        next(text for text in ceremony.summary.split("。") if text.startswith(start)) for start in ("10:30", "14:30")
    )
    assert wards_in(first) == "青葉区 旭区 神奈川区 港北区 都筑区 西区 保土ケ谷区 緑区".split()
    assert wards_in(second) == "泉区 磯子区 金沢区 港南区 栄区 瀬谷区 鶴見区 戸塚区 中区 南区".split()
    assert "1月7日まで" in ceremony.summary


def test_the_ceremony_of_kawasaki_is_at_the_stadium_not_at_the_arena_of_the_years_before():
    ceremony = picked("kawasaki-hatachi-2027")
    day = date(2027, 1, 11)
    assert sessions(ceremony) == [(day, time(10, 30), time(12, 0)), (day, time(13, 30), time(15, 0))]
    assert "等々力陸上競技場" in ceremony.venue_name and "アリーナ" not in ceremony.venue_name
    first, second = (
        next(text for text in ceremony.summary.split("。") if text.startswith(start)) for start in ("10:30", "13:30")
    )
    assert wards_in(first) == ["川崎区", "幸区", "中原区", "高津区"]
    assert wards_in(second) == ["宮前区", "多摩区", "麻生区"]


def test_the_opening_of_the_doors_and_the_reception_are_not_the_start_of_a_ceremony():
    for key in ("yokohama-hatachi-2027", "kawasaki-hatachi-2027"):
        starts = {held.start_time for held in picked(key).occurrences}
        assert starts.isdisjoint({time(9, 30), time(13, 0), time(9, 45), time(12, 45)}), key


@pytest.mark.parametrize(
    ("key", "ward", "day", "starts", "ends"),
    [
        ("yokohama-dezome-2027", "yokohama-naka", 10, time(10, 0), time(15, 0)),
        ("kawasaki-dezome-rinko-2027", "kawasaki-kawasaki", 10, time(10, 0), time(11, 20)),
        ("kawasaki-dezome-kawasaki-2027", "kawasaki-kawasaki", 9, time(13, 30), None),
        ("kawasaki-dezome-saiwai-2027", "kawasaki-saiwai", 10, time(10, 0), time(11, 30)),
        ("kawasaki-dezome-nakahara-2027", "kawasaki-nakahara", 10, time(10, 0), None),
        ("kawasaki-dezome-takatsu-2027", "kawasaki-takatsu", 10, time(13, 0), None),
        ("kawasaki-dezome-miyamae-2027", "kawasaki-miyamae", 9, time(10, 20), None),
        ("kawasaki-dezome-tama-2027", "kawasaki-tama", 10, time(10, 30), None),
        ("kawasaki-dezome-asao-2027", "kawasaki-asao", 9, time(10, 0), time(11, 40)),
        ("yokohama-dezome-minami-2027", "yokohama-minami", 5, time(13, 0), time(15, 30)),
        ("yokohama-dezome-tsurumi-2027", "yokohama-tsurumi", 9, time(10, 15), time(11, 0)),
        ("yokohama-dezome-kanagawa-2027", "yokohama-kanagawa", 9, time(10, 0), time(12, 0)),
        ("yokohama-dezome-asahi-2027", "yokohama-asahi", 9, time(10, 0), time(12, 0)),
        ("yokohama-dezome-isogo-2027", "yokohama-isogo", 9, time(10, 0), time(12, 30)),
        ("yokohama-dezome-kohoku-2027", "yokohama-kohoku", 9, time(10, 0), time(12, 50)),
        ("yokohama-dezome-midori-2027", "yokohama-midori", 9, time(10, 0), time(12, 30)),
        ("yokohama-dezome-aoba-2027", "yokohama-aoba", 9, time(9, 50), time(12, 25)),
        ("yokohama-dezome-totsuka-2027", "yokohama-totsuka", 9, time(10, 0), time(12, 15)),
        ("yokohama-dezome-sakae-2027", "yokohama-sakae", 9, time(10, 0), time(12, 0)),
        ("yokohama-dezome-izumi-2027", "yokohama-izumi", 9, time(10, 0), None),
        ("yokohama-dezome-seya-2027", "yokohama-seya", 9, time(10, 0), time(11, 55)),
    ],
)
def test_the_new_year_drills_of_the_fire_brigades_have_the_day_of_each_district_and_an_end_only_where_it_is_written(
    key, ward, day, starts, ends
):
    record = picked(key)
    assert (record.city_slug, sessions(record)) == (ward, [(date(2027, 1, day), starts, ends)])


def test_a_drill_held_in_two_places_names_both_since_a_visitor_would_otherwise_wait_at_the_wrong_one():
    for key, places in {
        "yokohama-dezome-minami-2027": ("南公会堂", "南消防署"),
        "yokohama-dezome-aoba-2027": ("青葉公会堂", "第2駐車場"),
        "yokohama-dezome-totsuka-2027": ("戸塚公会堂", "柏尾川"),
        "yokohama-dezome-izumi-2027": ("泉公会堂", "和泉遊水地"),
        "yokohama-dezome-seya-2027": ("瀬谷公会堂", "二ツ橋公園"),
    }.items():
        assert all(place in picked(key).venue_name for place in places), key
    assert "別の会場（東芝 横浜事業所の構内）" in picked("yokohama-dezome-isogo-2027").summary


def test_a_drill_that_the_public_cannot_watch_in_bad_weather_says_so():
    assert "雨のときは、一般の人が見られる行事は中止" in picked("yokohama-dezome-kanagawa-2027").summary
    assert "荒天のときは一般の観覧が中止" in picked("yokohama-dezome-kohoku-2027").summary
    assert "雨のときは、第1部だけ" in picked("yokohama-dezome-seya-2027").summary
