import csv
import io
from datetime import date
from unittest.mock import create_autospec

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.kanagawa_parks import KANAGAWA_PARKS, NEEDS, PAGE, PLAY, park_closed, park_facts, park_hours
from info_pipeline.http import FetchResult, PoliteFetcher

CSV = "https://www.pref.kanagawa.jp/documents/28336/140007_park_20260708.csv"
NOTHING = dict.fromkeys([*PLAY, "砂場", "芝生広場", "水遊び", "トイレ", "無料駐車場", "有料駐車場"], "0")
SMALL = {"ID": "10004", "名称": "東寺尾中台公園", "所在地": "神奈川県横浜市鶴見区東寺尾中台34"}


def table(*rows: dict[str, str]) -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, ["地方公共団体名", *NEEDS], restval="")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8-sig")


def record(**columns: str):
    fetcher = create_autospec(PoliteFetcher, instance=True)
    pages = {PAGE: b'<a href="/documents/28336/140007_park_20260708.csv">CSV</a>', CSV: table(SMALL | columns)}
    fetcher.get.side_effect = lambda url: FetchResult(url, 200, "text/csv", pages[url])
    [document] = KANAGAWA_PARKS.fetch(fetcher)
    assert document.url == PAGE
    [park] = KANAGAWA_PARKS.extract(document, ExtractContext(today=date(2026, 12, 30)))
    return park


def test_makes_a_park_with_its_play_equipment_and_no_position_since_the_file_has_none():
    park = record(ブランコ="1", すべり台="-", 砂場="1", トイレ="0")
    assert (park.kind, park.category_slug, park.city_slug) == ("spot", "park", "yokohama-tsurumi")
    assert (park.external_key, park.name, park.address) == ("10004", "東寺尾中台公園", "横浜市鶴見区東寺尾中台34")
    assert park.amenities == {"playground": "yes", "sandbox": "yes"}
    assert park.summary == "施設：ブランコ、砂場"
    assert (park.latitude, park.longitude, park.hours_text, park.closed_days_text) == (None, None, None, None)


def test_equipment_is_absent_only_when_every_column_says_so_and_unknown_when_one_is_not_known():
    assert record(**NOTHING).amenities == {"playground": "no", "sandbox": "no", "parking": "no"}
    assert record(**NOTHING | {"すべり台": "-", "有料駐車場": ""}).amenities == {"sandbox": "no"}


def test_paid_and_free_parking_both_count_as_parking():
    assert record(有料駐車場="1", 無料駐車場="0").amenities == {"parking": "yes"}


def test_a_park_without_any_equipment_is_kept_since_its_place_alone_is_of_use_on_a_map():
    park = record(**NOTHING)
    assert park.summary is None and park.address


def test_uses_parks_of_the_two_cities_whoever_runs_them():
    facts = park_facts(
        table(
            {
                "ID": "3947",
                "地方公共団体名": "神奈川県",
                "名称": "東高根森林公園",
                "所在地": "川崎市宮前区神木本町2-10-1",
            },
            {"ID": "9", "地方公共団体名": "川崎市", "名称": "富士見公園", "所在地": "神奈川県川崎市川崎区富士見1"},
            {"ID": "1", "地方公共団体名": "鎌倉市", "名称": "鎌倉中央公園", "所在地": "神奈川県鎌倉市山崎1667"},
        )
    )
    assert [(fact["name"], fact["area"]) for fact in facts] == [
        ("東高根森林公園", "kawasaki-miyamae"),
        ("富士見公園", "kawasaki-kawasaki"),
    ]


def test_a_file_without_the_two_cities_or_without_a_column_is_an_error():
    with pytest.raises(LookupError):
        park_facts(table({"ID": "1", "名称": "鎌倉中央公園", "所在地": "神奈川県鎌倉市山崎1667"}))
    with pytest.raises(LookupError, match="砂場"):
        park_facts("ID,名称,所在地\n1,a,b\n".encode())


@pytest.mark.parametrize("between", ["", "\n"])
def test_the_hours_of_the_seasons_and_of_the_office_are_said_in_short(between):
    seasons = between.join(
        [
            "公園：3～5月、8～9月/午前8時30分～午後６時",
            "6～7月/午前8時30分～午後７時",
            "10～2月/午前8時30分～午後５時",
        ]
    )
    assert park_hours(seasons) == "3〜5月・8〜9月は8:30〜18:00、6〜7月は8:30〜19:00、10〜2月は8:30〜17:00"
    office = f"管理事務所：午前8時30分～午後５時{between}その他各施設により異なる。"
    assert park_hours(office) == "管理事務所は8:30〜17:00"


@pytest.mark.parametrize("between", ["", "\n"])
def test_the_closing_days_name_the_park_and_the_office_apart(between):
    assert park_closed("公園：12月29日～1月3日") == "12月29日〜1月3日"
    closed = f"公園：無休{between}管理事務所・ビジターセンター・ワークセンター：年末年始"
    assert park_closed(closed) == "公園は無休。管理事務所・ビジターセンター・ワークセンターは年末年始"


def test_a_text_too_long_to_be_read_at_a_glance_is_left_out():
    assert park_hours("施設ごとに違う" * 20) is None
    assert park_closed("施設ごとに違う" * 20) is None
    assert (park_hours(""), park_closed("")) == (None, None)
