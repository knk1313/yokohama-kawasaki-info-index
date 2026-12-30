import json
from datetime import date
from unittest.mock import create_autospec

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.kanagawa_libraries import KANAGAWA_LIBRARIES, PAGE, library_facts
from info_pipeline.http import FetchResult, PoliteFetcher

HEADER = (
    "ID,設置者,名称,所在地,電話番号,緯度,経度,"
    "利用可能曜日,開始時間,終了時間,利用可能日時特記事項,URL,飲食スペース（1＝有、0＝無）"
)
CITY_NOTE = "土・日・祝9：30～17：00。定期休館日：第3月曜日（祝日は除く）、年末年始、特別整理期間。"
YOKOHAMA_NOTE = (
    "土・日・月・祝（休）日、12月28日9：30～17：00、１月４日正午～17：00。"
    "定期休館日：施設点検日（月1回）、年末年始、特別整理日（3日間）。"
)
CSV = "https://www.pref.kanagawa.jp/documents/23073/140007_public_facility_library20260708.csv"


def row(
    key="0200000024",
    name="川崎市立幸図書館",
    address="神奈川県川崎市幸区戸手本町1-11-2",
    days="月火水木金土日",
    opens="09:30:00",
    closes="19:00:00",
    note=CITY_NOTE,
    eating="0",
):
    return (
        f"{key},川崎市,{name},{address},000-000-0000,35.54423808,139.6875913,{days},{opens},{closes},{note},"
        f"https://www.library.example.jp/,{eating}"
    )


def table(*rows: str) -> bytes:
    return "\n".join([HEADER, *rows]).encode("utf-8-sig")


def records(*rows: str):
    fetcher = create_autospec(PoliteFetcher, instance=True)
    pages = {
        PAGE: '<a href="/documents/23073/140007_public_facility_library20260708.csv">一覧（CSV）</a>'.encode(),
        CSV: table(*rows),
    }
    fetcher.get.side_effect = lambda url: FetchResult(url, 200, "text/csv", pages[url])
    [document] = KANAGAWA_LIBRARIES.fetch(fetcher)
    return document, KANAGAWA_LIBRARIES.extract(document, ExtractContext(today=date(2026, 12, 30)))


def test_makes_a_library_from_a_row_of_the_two_cities():
    _, [library] = records(row())
    assert (library.kind, library.category_slug, library.city_slug) == ("facility", "library", "kawasaki-saiwai")
    assert (library.external_key, library.name) == ("0200000024", "川崎市立幸図書館")
    assert library.address == "川崎市幸区戸手本町1-11-2"
    assert (library.latitude, library.longitude) == (35.544238, 139.687591)
    assert library.hours_text == "平日 9:30〜19:00、土・日・祝日 9:30〜17:00"
    assert library.closed_days_text == "第3月曜日（祝日の場合は開館）、年末年始、特別整理期間"
    assert library.official_url == "https://www.library.example.jp/"
    assert library.source_url == PAGE


def test_libraries_of_other_cities_are_not_used():
    facts = library_facts(table(row(), row(key="0300000001", name="相模原市立図書館", address="神奈川県相模原市1-1")))
    assert [fact["id"] for fact in facts] == ["0200000024"]


def test_a_file_without_the_two_cities_is_an_error():
    with pytest.raises(LookupError):
        library_facts(table(row(address="神奈川県相模原市1-1")))


@pytest.mark.parametrize(
    ("changes", "hours"),
    [
        (
            {"note": YOKOHAMA_NOTE},
            "火〜金 9:30〜19:00、土・日・月・祝日 9:30〜17:00（12月28日は9:30〜17:00。1月4日は12:00〜17:00）",
        ),
        (
            {"note": "火・木・金 9:30～20:30、土日祝 9:30~17:00"},
            "月・水 9:30〜19:00、火・木・金 9:30〜20:30、土・日・祝日 9:30〜17:00",
        ),
        ({"note": "第2土曜日は9:30～17:00"}, "9:30〜19:00（第2土曜日は9:30〜17:00）"),
        ({"note": "夏季は開館時間を延長します。定期休館日：月曜日"}, "9:30〜19:00（夏季は開館時間を延長します）"),
        ({"note": "開館時間は季節と曜日と階によって大きく変わります。" * 4}, None),
        (
            {"days": "月火水木金土", "note": "土・祝9：30～17：30、定期休館日：日曜日（祝日も含む）、年末年始"},
            "平日 9:30〜19:00、土・祝日 9:30〜17:30",
        ),
        (
            {"days": "火水木金土日", "note": "土・日・祝 9：00～17：00。定期休館日：月曜日（祝日は除く）"},
            "火〜金 9:30〜19:00、土・日・祝日 9:00〜17:00",
        ),
        ({"note": "土・日・祝9：30～19：00。定期休館日：第3月曜日"}, "9:30〜19:00"),
        ({"note": ""}, "9:30〜19:00"),
        ({"opens": "", "note": ""}, None),
    ],
)
def test_the_hours_name_the_days_that_differ(changes, hours):
    assert library_facts(table(row(**changes)))[0]["hours"] == hours


def test_the_new_year_dates_are_added_when_the_note_says_open_on_dec_28_and_again_from_jan_4():
    [fact] = library_facts(table(row(note=YOKOHAMA_NOTE)))
    assert fact["closed"] == "施設点検日（月1回）、年末年始（12月29日〜1月3日）、特別整理日（3日間）"


def test_eating_is_allowed_where_there_is_a_space_for_it_and_is_not_called_forbidden_where_there_is_none():
    _, [with_space, without] = records(row(eating="1"), row(key="2", name="川崎市立中原図書館"))
    assert (with_space.amenities, without.amenities) == ({"food_allowed": "yes"}, {})


def test_the_body_has_one_address_whatever_the_date_in_the_file_name_and_no_phone_number():
    document, _ = records(row())
    assert document.url == PAGE
    assert "000-000-0000" not in document.body.decode()
    assert json.loads(document.body)[0]["area"] == "kawasaki-saiwai"
