import csv
import io
import json
from datetime import date
from unittest.mock import create_autospec

import pytest

from info_pipeline.adapters import kanagawa_parks
from info_pipeline.adapters.base import ExtractContext, PermanentExtractError
from info_pipeline.adapters.kawasaki_facilities import (
    CATEGORIES,
    CSV_URL,
    KAWASAKI_FACILITIES,
    NEEDS,
    PAGE,
    PARKS_URL,
)
from info_pipeline.adapters.standard_facilities import category_of
from info_pipeline.http import FetchResult, PoliteFetcher

PARK_CSV = "https://www.pref.kanagawa.jp/documents/28336/140007_park_20260708.csv"
CONTEXT = ExtractContext(today=date(2026, 12, 30))
HALL = {
    "ID": "141305000096",
    "名称": "幸市民館",
    "所在地_連結表記": "神奈川県川崎市幸区戸手本町1-11-2",
    "緯度": "35.5442",
    "経度": "139.6876",
    "開始時間": "9:00:00",
    "終了時間": "21:00:00",
    "利用可能時間特記事項": "休館日は毎月第3月曜日（祝日と重なる場合は翌日）、年末年始（12/29～1/3）、設備点検日",
    "URL": "http://www.city.example.jp/saiwai.html",
    "電話番号": "000-000-0000",
    "説明": "市の施設の説明文",
}
CITY_PARK = {
    "ID": "141305000137",
    "名称": "富士見公園",
    "所在地_連結表記": "神奈川県川崎市川崎区富士見1丁目・2丁目",
}


def table(columns: list[str], rows: list[dict[str, str]]) -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, columns, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("cp932")


def fetched(*rows: dict[str, str], listed: tuple[tuple[str, str], ...] = (), parks_fail: bool = False):
    parks = [{"ID": str(i), "名称": name, "所在地": address} for i, (name, address) in enumerate(listed, 1)]
    parks.append({"ID": "99", "名称": "羽衣街庭", "所在地": "神奈川県横浜市中区羽衣町3丁目64"})
    pages = {
        CSV_URL: table([*NEEDS, "POIコード", "利用可能曜日", "電話番号", "説明"], list(rows)),
        kanagawa_parks.PAGE: b'<a href="/documents/28336/140007_park_20260708.csv">CSV</a>',
        PARK_CSV: table(list(kanagawa_parks.NEEDS), parks),
    }

    def get(url: str) -> FetchResult:
        if parks_fail and url == PARK_CSV:
            raise ConnectionError(url)
        return FetchResult(url, 200, "text/csv", pages[url])

    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.side_effect = get
    return KAWASAKI_FACILITIES.fetch(fetcher)


def facility(**changes: str):
    documents = fetched(HALL | changes, CITY_PARK)
    [record] = KAWASAKI_FACILITIES.extract(documents[0], CONTEXT)
    return record


def parks(documents):
    [document] = [document for document in documents if document.url == PARKS_URL]
    return KAWASAKI_FACILITIES.extract(document, CONTEXT)


def test_makes_a_facility_from_a_row():
    hall = facility()
    assert (hall.kind, hall.category_slug, hall.city_slug) == ("facility", "community-center", "kawasaki-saiwai")
    assert (hall.external_key, hall.name) == ("141305000096", "幸市民館")
    assert hall.address == "川崎市幸区戸手本町1-11-2"
    assert (hall.latitude, hall.longitude) == (35.5442, 139.6876)
    assert hall.hours_text == "9:00〜21:00"
    assert hall.closed_days_text == "第3月曜日（祝日の場合は翌日）、年末年始（12月29日〜1月3日）、設備点検日"
    assert (hall.source_url, hall.official_url) == (PAGE, "http://www.city.example.jp/saiwai.html")


def test_phone_numbers_and_descriptions_do_not_enter_the_stored_body():
    for document in fetched(HALL, CITY_PARK):
        assert "000-000-0000" not in document.body.decode() and "説明文" not in document.body.decode()


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("川崎市岡本太郎美術館", "museum"),
        ("川崎市藤子・Ｆ・不二雄ミュージアム", "museum"),
        ("川崎市青少年科学館", "museum"),
        ("アートガーデンかわさき特別展示室（川崎浮世絵ギャラリー）", "museum"),
        ("東海道かわさき宿交流館", "museum"),
        ("王禅寺エコ暮らし環境館", "museum"),
        ("ミューザ川崎シンフォニーホール", "culture"),
        ("スポーツ・文化総合センター（カルッツかわさき）", "culture"),
        ("川崎市国際交流センター", "culture"),
        ("とどろきアリーナ", "sports"),
        ("石川記念武道館", "sports"),
        ("王禅寺余熱利用市民施設（ヨネッティー王禅寺）", "sports"),
        ("教育文化会館大師分館", "community-center"),
        ("有馬・野川生涯学習支援施設（アリーノ）", "community-center"),
        ("川崎市総合福祉センター（エポックなかはら）", "community-center"),
        ("川崎市公文書館", "other"),
        ("川崎市視覚障害者情報文化センター", "other"),
        ("川崎区役所", None),
        ("川崎区役所道路公園センター", None),
        ("かわさき市税事務所", None),
        ("浮島処理センター", None),
        ("川崎休日急患診療所", None),
        ("川崎市総合リハビリテーション推進センター", None),
        ("福祉パルかわさき", None),
        ("川崎市看護大学", None),
        ("川崎競輪場", None),
        ("川崎市立川崎病院", None),
        ("かわさき北部斎苑", None),
    ],
)
def test_the_name_tells_a_place_people_go_out_to_from_an_office(name, category):
    assert category_of(name, CATEGORIES) == category


def test_museums_are_spots():
    museum = facility(名称="川崎市平和館")
    assert (museum.kind, museum.category_slug) == ("spot", "museum")


def test_a_place_that_says_neither_hours_nor_closing_days_is_not_listed_since_it_may_be_shut():
    closed_museum = HALL | {"ID": "11", "名称": "川崎市市民ミュージアム"}
    closed_museum |= {"開始時間": "", "終了時間": "", "利用可能時間特記事項": ""}
    documents = fetched(HALL, closed_museum, CITY_PARK)
    assert [r.name for r in KAWASAKI_FACILITIES.extract(documents[0], CONTEXT)] == ["幸市民館"]


@pytest.mark.parametrize(
    ("note", "hours", "closed"),
    [
        (
            "利用可能時間は9:00～21:00（平日）、9:00～17:00（土日祝日）、休館は年末年始（12/29～1/3）、施設点検日",
            "平日 9:00〜21:00、土・日・祝日 9:00〜17:00",
            "年末年始（12月29日〜1月3日）、施設点検日",
        ),
        (
            "利用可能時間は9:00～20:30、9:00～16:30（日曜、祝日）。"
            "休館日は月曜日（祝日の場合は開館）、年末年始（12月28日～1月4日）",
            "火〜土 9:00〜20:30、日・祝日 9:00〜16:30",
            "月曜日（祝日の場合は開館）、年末年始（12月28日〜1月4日）",
        ),
        (
            "利用可能時間は図書館10:00～18:00（平日）、10:00～17:00（土日、祝日）、市民館9：00～21：00。"
            "休館は第3月曜日（休日に当たる場合はその直後の休日でない日）、設備点検日。",
            "図書館は平日 10:00〜18:00、土・日・祝日 10:00〜17:00、市民館は9:00〜21:00",
            "第3月曜日（祝日の場合は翌平日）、設備点検日",
        ),
        (
            "利用可能時間は9:30～17:00（3～10月）、9:30～16:30（11～2月）。"
            "休館日は月曜日（祝日の場合は開園 ）、祝日の翌日（土日・祝日の場合は開園）、臨時休園あり",
            "3〜10月は9:30〜17:00、11〜2月は9:30〜16:30",
            "月曜日（祝日の場合は開園）、祝日の翌日（土・日曜日に当たる場合は開園）、臨時休園日",
        ),
        (
            "日曜・祝日、12/28、1/4は午後5時半閉館。休館日は年末年始(12/29～1/3）",
            "月〜土 9:00〜21:00、日・祝日 9:00〜17:30（12月28日は17:30まで。1月4日は17:30まで）",
            "年末年始（12月29日〜1月3日）",
        ),
        (
            "ホール利用の無い日の終了時刻は20:00。原則年中無休※施設保守点検日等は休館",
            "9:00〜21:00（ホールの利用がない日は20:00まで）",
            "原則年中無休（施設保守点検日は休館）",
        ),
        (
            "入場は16:00まで。休館日は水曜日（水曜日が祝日の場合は翌平日が休館）、年末年始(12/28-1/3)",
            "9:00〜21:00（最終入館は16:00まで）",
            "水曜日（祝日の場合は翌平日）、年末年始（12月28日〜1月3日）",
        ),
    ],
)
def test_the_note_is_split_into_hours_and_closing_days(note, hours, closed):
    hall = facility(利用可能時間特記事項=note)
    assert (hall.hours_text, hall.closed_days_text) == (hours, closed)


@pytest.mark.parametrize(
    ("note", "closed"),
    [
        (
            "休館日は施設点検日（毎月第2月曜日※祝日の場合は、その翌日）、年末年始（12/29～1/3）",
            "第2月曜日（祝日の場合は翌日）、年末年始（12月29日〜1月3日）",
        ),
        (
            "休館日は第3月曜日（施設点検日）、年末年始（年末年始(12/29～1/3）",
            "第3月曜日、年末年始（12月29日〜1月3日）",
        ),
        (
            "休館日は月曜日・祝日・月曜日にあたる祝日の翌日・年末年始・図書整理期間",
            "月曜日、祝日、月曜日にあたる祝日の翌日、年末年始、図書整理期間",
        ),
        ("休館日は月火・年末年始(12/28-1/4)", "月・火曜日、年末年始（12月28日〜1月4日）"),
        (
            "休館日は毎週月曜日、祝日（休日が月曜のときは直後の休日でない日）",
            "月曜日、祝日（休日が月曜のときは直後の休日でない日）",
        ),
    ],
)
def test_closing_days_are_said_the_same_way_whoever_wrote_them(note, closed):
    assert facility(利用可能時間特記事項=note).closed_days_text == closed


def test_weekdays_missing_from_the_open_days_are_added_when_the_note_names_no_weekday():
    note = "祝日、年末年始（12/29～1/3）は休館。※日曜日が祝日のときは開館"
    shelter = facility(名称="川崎市動物愛護センター", 利用可能曜日="日月火水木", 利用可能時間特記事項=note)
    assert shelter.closed_days_text == "金・土曜日、祝日（日曜日に当たる場合は開館）、年末年始（12月29日〜1月3日）"


def test_a_rule_for_holidays_in_a_sentence_of_its_own_is_kept_with_the_days_it_is_about():
    rule = "※月曜日、第3火曜日が国民の休日に当たるときは、直後の休日でない日"
    note = f"休館日は毎週月曜日、毎月第3火曜日（設備点検日）、年末年始（12/29～1/3）。{rule}"
    assert facility(利用可能時間特記事項=note).closed_days_text == (
        "月曜日（祝日の場合は翌平日）、第3火曜日（祝日の場合は翌平日）、年末年始（12月29日〜1月3日）"
    )
    unlike = facility(利用可能時間特記事項="休館日は月曜日。全館点検の週が祝日の場合は翌日")
    assert unlike.closed_days_text == "月曜日。全館点検の週が祝日の場合は翌日"


@pytest.mark.parametrize(
    ("note", "hours"),
    [
        ("受付8:30～20:00、利用9:00～22:00。", "9:00〜22:00（受付は8:30〜20:00）"),
        ("金曜日は20時閉館", "月・火・水・木・土・日 9:00〜21:00、金 9:00〜20:00"),
        ("閉館は日曜・祝日は17時", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("日曜日は17:00閉館。休館日は月曜日", "火〜土 9:00〜21:00、日 9:00〜17:00"),
        ("展示室は17時、図書室は19時閉館", "9:00〜21:00（展示室は17時、図書室は19時閉館）"),
        ("第2月曜は18時閉館", "9:00〜21:00（第2月曜は18時閉館）"),
        ("受付は20時まで", "9:00〜21:00（受付は20時まで）"),
        (f"{'各室の利用時間は曜日と季節により異なり、' * 4}18時閉館", None),
    ],
)
def test_a_note_on_hours_is_read_or_kept_as_written_and_a_long_one_leaves_the_hours_unknown(note, hours):
    assert facility(利用可能時間特記事項=f"{note}。休館日は年末年始").hours_text == hours


def test_a_park_is_listed_with_its_name_and_address_and_no_position():
    [park] = parks(fetched(HALL, CITY_PARK))
    assert (park.kind, park.category_slug, park.city_slug) == ("spot", "park", "kawasaki-kawasaki")
    assert (park.external_key, park.name) == ("141305000137", "富士見公園")
    assert park.address == "川崎市川崎区富士見1丁目・2丁目"
    assert (park.latitude, park.longitude, park.amenities) == (None, None, {})


def test_the_code_for_the_kind_of_place_tells_a_park_and_the_name_does_when_the_code_is_empty():
    rows = [
        CITY_PARK | {"ID": "1", "名称": "生田ばら苑", "POIコード": "1003"},
        CITY_PARK | {"ID": "2", "名称": "川崎区役所道路公園センター", "POIコード": "1399"},
        CITY_PARK | {"ID": "3", "名称": "川崎区役所道路公園センター"},
        CITY_PARK | {"ID": "4", "名称": "小向西町緑道"},
    ]
    assert [park.external_key for park in parks(fetched(HALL, *rows))] == ["1", "4"]


def test_a_list_of_blocks_in_an_address_is_not_cut_in_two():
    path = CITY_PARK | {
        "名称": "さいわい緑道（旧 河原町緑道）",
        "所在地_連結表記": "神奈川県川崎市幸区河原町、神明町１，２丁目地内",
    }
    [park] = parks(fetched(HALL, path))
    assert (park.name, park.address) == ("さいわい緑道（旧 河原町緑道）", "川崎市幸区河原町、神明町1・2丁目地内")


def test_a_park_the_prefecture_lists_in_the_same_ward_is_left_to_it_since_that_list_has_play_equipment():
    in_another_ward = CITY_PARK | {"ID": "2", "所在地_連結表記": "川崎市麻生区富士見1"}
    documents = fetched(HALL, CITY_PARK, in_another_ward, listed=(("富士見公園", "神奈川県川崎市川崎区富士見1-1"),))
    assert [park.external_key for park in parks(documents)] == ["2"]


def test_when_the_prefecture_list_cannot_be_read_the_parks_wait_and_the_facilities_go_on():
    documents = fetched(HALL, CITY_PARK, parks_fail=True)
    assert [document.url for document in documents] == [CSV_URL]
    assert [failure.url for failure in documents.failures] == [PARKS_URL]


def test_a_changed_file_is_an_error_and_not_an_empty_city():
    with pytest.raises(LookupError):
        fetched(CITY_PARK)
    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.return_value = FetchResult(CSV_URL, 200, "text/csv", "番号,施設\n1,幸市民館\n".encode())
    with pytest.raises(LookupError, match="所在地_連結表記"):
        KAWASAKI_FACILITIES.fetch(fetcher)


def test_refuses_a_document_it_did_not_make():
    with pytest.raises(PermanentExtractError):
        KAWASAKI_FACILITIES.extract(FetchResult("https://example.com", 200, None, json.dumps([]).encode()), CONTEXT)
