import csv
import io
import json
from datetime import date

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.yokohama_facilities import (
    HIROBA_PAGE,
    PLAYROOMS_PAGE,
    YOKOHAMA_HIROBA,
    YOKOHAMA_PLAYROOMS,
)
from info_pipeline.http import FetchResult

CONTEXT = ExtractContext(today=date(2026, 12, 30))
CENTRE = {
    "ID": "DD01",
    "名称": "横浜市みほん地区センター",
    "所在地_連結表記": "神奈川県横浜市鶴見区生麦4-6-37",
    "緯度": "35.4968",
    "経度": "139.6700",
    "電話番号": "000-0000-0000",
    "団体名（施設管理団体）": "みほん協会",
    "定休日": "第三月曜日（祝日の場合はその翌日）",
    "定休日詳細": "年末年始の12月28日～1月4日は休館",
    "開始時間": "9:00",
    "終了時間": "21:00",
    "利用可能時間特記事項": "日曜・祝日は9：00～17：00\n※プレイルームの利用は17時まで",
    "説明": "説明の文",
    "料金（基本）": "プレイルームの利用は無料",
    "交通アクセス": "みほん駅から徒歩５分",
    "駐車場あり（1＝有、0＝無）": "0",
    "食事持ち込みOK（1＝OK、0＝NG）": "1",
    "URL": "https://example.com/centre",
}
HIROBA = {
    "名称": "つどいの広場　みほん",
    "種別": "親と子のつどいの広場",
    "所在地_連結表記": "神奈川県横浜市港南区笹下2-21-12",
    "緯度": "35.3900",
    "経度": "139.5900",
}


def table(*rows: dict[str, str]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


class Pages:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages

    def get(self, url: str) -> FetchResult:
        return FetchResult(url, 200, "text/csv", self.pages[url])


def read(adapter, page: str, body: bytes):
    folder = page.removesuffix(".html") + ".files"
    name = page.rsplit("/", 1)[1].removesuffix(".html")
    html = f'<a href="{name}.files/0021_20241106.pdf">ちらし</a><a href="{name}.files/0040_20270401.csv">CSV</a>'
    fetcher = Pages({page: html.encode(), f"{folder}/0040_20270401.csv": body})
    (document,) = adapter.fetch(fetcher)
    return document, adapter.extract(document, CONTEXT)


def test_finds_the_table_on_the_page_although_its_file_name_changes_with_the_date():
    document, _ = read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table(CENTRE))
    assert document.url == PLAYROOMS_PAGE


def test_a_centre_with_a_playroom_keeps_its_hours_closed_days_and_position():
    _, (record,) = read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table(CENTRE))
    assert (record.external_key, record.name, record.city_slug, record.category_slug) == (
        "DD01",
        "みほん地区センター",
        "yokohama-tsurumi",
        "community-center",
    )
    assert record.address == "横浜市鶴見区生麦4-6-37"
    assert record.hours_text == "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"
    assert record.closed_days_text == "第3月曜日（祝日の場合は翌日）、年末年始（12月28日〜1月4日）"
    assert (record.fee_text, record.is_free) == ("プレイルームの利用は無料", None)
    assert record.amenities == {"parking": "no", "food_allowed": "yes"}
    assert (record.latitude, record.official_url) == (35.4968, "https://example.com/centre")


@pytest.mark.parametrize(
    ("note", "hours"),
    [
        ("土曜・日曜・祝日は9：00～17：00", "平日 9:00〜21:00、土・日・祝日 9:00〜17:00"),
        ("土日祝日は9：00～17：00", "平日 9:00〜21:00、土・日・祝日 9:00〜17:00"),
        ("", "9:00〜21:00"),
    ],
)
def test_hours_are_said_only_for_the_days_the_note_leaves_to_them(note, hours):
    _, (record,) = read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table(CENTRE | {"利用可能時間特記事項": note}))
    assert record.hours_text == hours


def test_a_closed_day_that_moves_in_some_months_says_so():
    row = CENTRE | {"定休日": "基本第3月曜日（月１回中図書館施設点検日に準じて例外月あり）"}
    _, (record,) = read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table(row))
    assert record.closed_days_text == "第3月曜日、年末年始（12月28日〜1月4日）。変わる月もある"


def test_the_stored_table_holds_no_phone_group_or_description():
    document, _ = read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table(CENTRE))
    text = document.body.decode()
    assert not any(word in text for word in ("000-0000", "みほん協会", "説明の文"))


def test_a_table_without_the_known_columns_is_an_error():
    with pytest.raises(LookupError):
        read(YOKOHAMA_PLAYROOMS, PLAYROOMS_PAGE, table({"施設": "みほん"}))


def test_a_page_without_a_table_is_an_error():
    with pytest.raises(LookupError):
        YOKOHAMA_HIROBA.fetch(Pages({HIROBA_PAGE: b"<html></html>"}))


def test_a_hiroba_becomes_a_childcare_place_known_by_its_name():
    _, (record,) = read(YOKOHAMA_HIROBA, HIROBA_PAGE, table(HIROBA))
    assert (record.external_key, record.name, record.category_slug, record.city_slug) == (
        "つどいの広場 みほん",
        "つどいの広場 みほん",
        "childcare",
        "yokohama-konan",
    )
    assert (record.latitude, record.hours_text) == (35.39, None)


def test_a_position_outside_the_region_or_shared_by_two_addresses_is_dropped_and_the_place_stays():
    rows = [
        HIROBA | {"名称": "甲", "緯度": "35.690395", "経度": "139.7661275"},
        HIROBA | {"名称": "乙", "所在地_連結表記": "神奈川県横浜市緑区台村町1"},
        HIROBA | {"名称": "丙", "所在地_連結表記": "神奈川県横浜市緑区台村町2"},
        HIROBA | {"名称": "丁", "緯度": "35.4000"},
    ]
    _, records = read(YOKOHAMA_HIROBA, HIROBA_PAGE, table(*rows))
    assert [record.latitude for record in records] == [None, None, None, 35.4]


def test_two_places_with_one_name_are_told_apart_by_their_address():
    rows = [HIROBA, HIROBA | {"所在地_連結表記": "神奈川県横浜市緑区台村町1", "緯度": "35.5"}]
    document, records = read(YOKOHAMA_HIROBA, HIROBA_PAGE, table(*rows))
    assert len({record.external_key for record in records}) == 2
    assert len(json.loads(document.body)) == 2


def test_the_open_data_licence_and_the_note_on_changes_are_stated():
    for adapter in (YOKOHAMA_PLAYROOMS, YOKOHAMA_HIROBA):
        assert (adapter.spec.license, adapter.spec.open_data) == ("CC BY 4.0", True)
        assert adapter.spec.attribution.endswith("を加工して作成")
