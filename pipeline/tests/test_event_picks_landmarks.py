from datetime import date, time

import pytest

from tests.test_event_picks import PICKED, picked, read, sessions

PLUM = "yokohama-okurayama-kanbaikai-2027"
BONSAI = "yokohama-sankeien-bonsai-2027"
TENJIN = "yokohama-sankeien-hatsutenjin-2027"
TEA = "yokohama-sankeien-chakai-2027"
LIGHTS = "yokohama-miraito-2026"
ZOO = "yokohama-zoorasia-hotel-snack-2027"
MARKET = "yokohama-market-open-2027-01"
BLOSSOM_LIGHTS = "yokohama-ookagawa-lightup-2027"
BLOSSOM = "yokohama-minami-sakura-2027"
EXPO = "yokohama-green-expo-2027"


@pytest.mark.parametrize(
    ("key", "ward", "category", "held"),
    [
        (PLUM, "kohoku", "festival", [(date(2027, 2, day), time(10), time(15)) for day in (20, 21)]),
        (TENJIN, "naka", "festival", [(date(2027, 1, 25), time(11), None)]),
        (ZOO, "asahi", "kids", [(date(2027, month, day), time(14, 15), None) for month, day in ((1, 17), (2, 21))]),
        (MARKET, "kanagawa", "festival", [(date(2027, 1, day), time(8), time(10)) for day in (9, 16, 23, 30)]),
        (
            BLOSSOM,
            "minami",
            "festival",
            [(date(2027, 3, 20), time(14), time(19)), (date(2027, 3, 21), time(10), time(15))],
        ),
    ],
)
def test_a_well_known_event_has_the_days_and_hours_of_its_official_page_and_an_end_only_where_it_is_written(
    key, ward, category, held
):
    record = picked(key)
    assert (record.city_slug, record.category_slug, sessions(record)) == (f"yokohama-{ward}", category, held)


def test_the_tea_gathering_lists_its_nine_rounds_since_a_visitor_books_one_of_them_and_cannot_come_at_any_time():
    rounds = [
        time(9),
        time(9, 45),
        time(10, 30),
        time(11, 15),
        time(12),
        time(12, 45),
        time(13, 30),
        time(14, 15),
        time(15),
    ]
    gathering = picked(TEA)
    assert sessions(gathering) == [(date(2027, 2, 14), start, None) for start in rounds]
    assert "各回24人" in gathering.summary and "約90分" in gathering.summary


@pytest.mark.parametrize(
    ("key", "ward", "first", "last", "hours"),
    [
        (LIGHTS, "nishi", date(2026, 11, 13), date(2027, 3, 31), "16:00〜23:00"),
        (BLOSSOM_LIGHTS, "minami", date(2027, 3, 19), date(2027, 4, 4), "18:00〜21:00"),
        (EXPO, "seya", date(2027, 3, 19), date(2027, 9, 26), "9:30〜21:30（最終入場は21:00）"),
    ],
)
def test_a_period_has_its_hours_in_the_summary_and_not_as_one_session_that_would_last_from_the_first_day_to_the_last(
    key, ward, first, last, hours
):
    record = picked(key)
    [run] = record.occurrences
    assert record.city_slug == f"yokohama-{ward}"
    assert (run.starts_on, run.ends_on, run.days_known) == (first, last, False)
    assert run.start_time is run.end_time is None
    assert hours in record.summary


def test_the_bonsai_are_shown_every_day_of_the_period_since_the_garden_closes_only_at_the_end_of_december():
    days = [date(2027, 1, day) for day in range(10, 25)]
    shown = picked(BONSAI)
    assert shown.city_slug == "yokohama-naka"
    assert sessions(shown) == [(day, time(9), time(15, 30) if day == days[-1] else time(16)) for day in days]
    assert "休園日 12月26日～31日" in shown.evidence["occurrences"]


def test_the_market_is_not_open_on_january_2_and_february_waits_until_its_schedule_is_published():
    days = [run.starts_on for run in picked(MARKET).occurrences]
    assert date(2027, 1, 2) not in days and max(days) == date(2027, 1, 30)
    assert "休市のため 一般開放は中止" in picked(MARKET).evidence["occurrences"]


def test_the_tuna_show_and_the_vegetables_are_said_with_their_day_since_they_are_not_held_every_saturday():
    summary = picked(MARKET).summary
    assert "1月9日はマグロの解体ショー" in summary and "1月16日は野菜・果物・花" in summary
    assert "どちらも8:30から" in summary


def test_what_is_held_inside_a_garden_or_a_zoo_asks_for_the_admission_and_is_never_called_free_beside_it():
    for key in (BONSAI, TENJIN, TEA, ZOO):
        record = picked(key)
        assert record.is_free is False and "入園料" in record.fee_text and "入園料" in record.evidence["fee_text"], key
        assert "無料" not in record.fee_text, key


def test_the_number_of_pencils_is_left_out_since_the_page_says_both_100_and_200():
    shrine = picked(TENJIN)
    assert "先着" in shrine.summary and not any(number in shrine.summary for number in ("100", "200"))


def test_the_festival_and_the_lights_of_the_same_page_are_two_events_since_their_places_and_days_differ():
    assert picked(BLOSSOM).official_url == picked(BLOSSOM_LIGHTS).official_url
    assert "蒔田公園" in picked(BLOSSOM).venue_name and "観音橋〜清水橋" in picked(BLOSSOM_LIGHTS).venue_name
    assert "荒天のときは中止" in picked(BLOSSOM).summary


def test_the_expo_has_the_price_of_a_day_before_and_after_the_opening_since_the_advance_ticket_ends_with_it():
    expo = picked(EXPO)
    assert expo.is_free is False
    assert "前売り" in expo.fee_text and "4,900円" in expo.fee_text
    assert "開幕後" in expo.fee_text and "5,500円" in expo.fee_text


def test_the_expo_says_that_the_day_is_booked_ahead_since_a_visitor_with_only_a_ticket_would_be_turned_away():
    assert "来場する日時の予約が要ります" in picked(EXPO).summary
    assert "日時予約が必要" in picked(EXPO).evidence["summary"]


@pytest.mark.parametrize(
    ("site", "reason"),
    [
        ("kawasakidaishi.com", "asks to be told before anyone links to it"),
        ("chinatown.or.jp", "forbids any use of its information without permission"),
        ("expo2027yokohama.or.jp", "allows personal use only, so the pages of the city are read instead"),
    ],
)
def test_a_famous_event_known_only_from_a_site_with_such_terms_stays_out(site, reason):
    for record in read(PICKED, date(2027, 1, 1)):
        assert site not in f"{record.official_url} {' '.join(record.evidence.values())}", reason
