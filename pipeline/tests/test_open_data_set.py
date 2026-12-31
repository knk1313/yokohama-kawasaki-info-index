import csv
import io
import json
import subprocess
import sys
from dataclasses import replace
from datetime import date, time, timedelta
from unittest.mock import create_autospec

import pytest

from info_pipeline import records, texts
from info_pipeline.adapters import open_data_set, standard_facilities
from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.open_data_set import childcare_list, event_list, facility_list
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import Municipalities
from tests.other_areas import FICTIONAL, FLAT_FACTS, save

PAGE = "https://www.city.hibari.example.jp/opendata/index.html"
CSV_URL = "https://www.city.hibari.example.jp/opendata/files/992011_list.csv"
TODAY = date(2026, 12, 31)
CONTEXT = ExtractContext(today=TODAY)

NEW_FACILITY = {
    "全国地方公共団体コード": "992011",
    "ID": "9.92E+11",
    "地方公共団体名": "ひばり市",
    "名称": "ひばり市民ホール",
    "所在地_連結表記": "青空県ひばり市本町2-2-36",
    "所在地_市区町村": "ひばり市",
    "建物名等(方書)": "",
    "緯度": "35.5465005",
    "経度": "139.4395107",
    "電話番号": "(000)000-0000",
    "利用可能曜日": "月火水木金土日",
    "開始時間": "9:00:00",
    "終了時間": "22:00:00",
    "利用可能時間特記事項": "【休館日】第1・3月曜日（祝休日のときはその翌日）",
    "説明": "市の説明文",
    "URL": "https://hall.example.jp/",
    "POIコード": "",
    "備考": "担当は青空太郎",
}
OLD_FACILITY = {
    "都道府県コード又は市区町村コード": "992011",
    "NO": "1",
    "都道府県名": "青空県",
    "市区町村名": "ひばり市",
    "名称": "ひばり市民ホール",
    "住所": "青空県ひばり市本町2-2-36",
    "方書": "",
    "緯度": "35.5465005",
    "経度": "139.4395107",
    "電話番号": "(000)000-0000",
    "利用可能曜日": "月火水木金土日",
    "開始時間": "09:00",
    "終了時間": "22:00",
    "利用可能日時特記事項": "休館日：第1・3月曜日（祝休日のときはその翌日）",
    "説明": "市の説明文",
    "URL": "https://hall.example.jp/",
    "備考": "担当は青空太郎",
}
NEW_CHILDCARE = {
    "全国地方公共団体コード": "992011",
    "ID": "9.92E+11",
    "名称": "ひばり市子どもセンターまあち",
    "種別": "児童館",
    "所在地_連結表記": "青空県ひばり市中町1-31-22",
    "緯度": "35.548228",
    "経度": "139.448832",
    "電話番号": "(000)000-0000",
    "収容定員": "",
    "利用可能曜日": "日月水木金土",
    "開始時間": "10:00:00",
    "終了時間": "21:00:00",
    "利用可能日時特記事項": "毎週火曜日（祝日の場合は開館）、祝日の翌日、12月28日から1月4日は休館。",
    "URL": "https://maachi.example.jp/",
}
OLD_CHILDCARE = {
    "都道府県コード又は市区町村コード": "992011",
    "NO": "1",
    "市区町村名": "ひばり市",
    "名称": "ひばり市子どもセンターまあち",
    "種別": "児童館",
    "住所": "ひばり市中町1-31-22",
    "緯度": "35.548228",
    "経度": "139.448832",
    "利用可能曜日": "日月水木金土",
    "開始時間": "10:00",
    "終了時間": "21:00",
    "利用可能日時特記事項": "毎週火曜日（祝日の場合は開館）、祝日の翌日、12月28日から1月4日は休館。",
    "URL": "https://maachi.example.jp/",
}
NEW_EVENT = {
    "全国地方公共団体コード": "992011",
    "ID": "2612010101",
    "地方公共団体名": "青空県ひばり市",
    "イベント名": "星空観察会",
    "コンテンツURL": "",
    "状態": "",
    "開始日": "2027/1/15",
    "終了日": "2027/1/15",
    "開始時間": "18:00",
    "終了時間": "19:30",
    "開始日時特記事項": "受付開始　午後5時45分",
    "説明": "市の説明文",
    "料金(基本)": "0",
    "料金(詳細)": "",
    "連絡先名称": "青空太郎",
    "連絡先電話番号": "(000)000-0000",
    "主催者": "ひばり天文同好会",
    "対象者": "",
    "場所名称": "ひばり市民ホール",
    "所在地_連結標記": "ひばり市本町2-2-36",
    "緯度": "35.5465005",
    "経度": "139.4395107",
    "Web開催": "",
    "料金種別": "",
    "参加申込方法": "https://form.example.jp/event?id=1の応募フォームより応募",
    "URL": "https://www.city.hibari.example.jp/hoshi.html",
}
OLD_EVENT = {
    "都道府県コード又は市区町村コード": "992011",
    "NO": "1",
    "都道府県名": "青空県",
    "市区町村名": "ひばり市",
    "イベント名": "星空観察会",
    "開始日": "2027-01-15",
    "終了日": "2027-01-15",
    "開始時間": "18:00",
    "終了時間": "19:30",
    "開始日時特記事項": "受付開始　午後5時45分",
    "説明": "市の説明文",
    "料金(基本)": "0",
    "料金(詳細)": "",
    "連絡先名称": "青空太郎",
    "連絡先電話番号": "(000)000-0000",
    "主催者": "ひばり天文同好会",
    "場所名称": "ひばり市民ホール",
    "住所": "ひばり市本町2-2-36",
    "方書": "",
    "緯度": "35.5465005",
    "経度": "139.4395107",
    "参加申込方法": "https://form.example.jp/event?id=1の応募フォームより応募",
    "URL": "https://www.city.hibari.example.jp/hoshi.html",
}
LIST_FILE = """
from info_pipeline.adapters.open_data_set import childcare_list, event_list, facility_list

PAGE = "https://www.example.jp/opendata.html"
ADAPTERS = (
    facility_list("tsukuba-facilities", "公共施設一覧", PAGE, "082201_public_facility", city="tsukuba"),
    childcare_list("tsukuba-childcare", "子育て施設一覧", PAGE, "https://www.example.jp/preschool.csv"),
    event_list("ami-events", "イベント一覧", PAGE, "084433_event"),
)
"""
ASK = """
import json, sys
from pathlib import Path
from info_pipeline import area, areas
area.AREAS = Path(sys.argv[1])
areas.__path__ = [sys.argv[1]]
from datetime import date
from info_pipeline.adapters.base import ExtractContext
from info_pipeline.http import FetchResult
from info_pipeline.registry import ADAPTERS

class Site:
    def get(self, url):
        name = url.rsplit("/", 1)[-1]
        body = (Path(sys.argv[1]) / name).read_bytes()
        return FetchResult(url, 200, "text/csv", body)

for adapter in ADAPTERS.values():
    for document in adapter.fetch(Site()):
        for record in adapter.extract(document, ExtractContext(today=date(2026, 12, 31))):
            print(json.dumps([adapter.spec.slug, record.name, record.city_slug, record.address, record.latitude]))
"""
ONLY_FOR_THE_CITY = ("青空太郎", "000-0000", "市の説明文", "天文同好会")


@pytest.fixture(autouse=True)
def in_the_fictional_area(monkeypatch):
    here = Municipalities(FICTIONAL)
    monkeypatch.setattr(open_data_set, "HERE", here)
    monkeypatch.setattr(standard_facilities, "area_of", here.area_of)
    monkeypatch.setattr(open_data_set, "PREFECTURE", FICTIONAL.prefecture)
    monkeypatch.setattr(texts, "PREFECTURE", FICTIONAL.prefecture)
    monkeypatch.setattr(records, "BOUNDS", FICTIONAL.bounds)


def table(*rows: dict[str, str], encoding: str = "utf-8-sig") -> bytes:
    text = io.StringIO()
    columns = list(dict.fromkeys(column for row in rows for column in row))
    writer = csv.DictWriter(text, columns, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode(encoding)


def fetched(adapter, *rows: dict[str, str], pages: dict[str, bytes] | None = None):
    served = pages or {CSV_URL: table(*rows)}
    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.side_effect = lambda url: FetchResult(url, 200, "text/csv", served[url])
    adapter = replace(adapter, today=lambda: TODAY)
    return adapter.fetch(fetcher)


def read(adapter, *rows: dict[str, str], **options):
    documents = fetched(adapter, *rows, **options)
    assert all(adapter.extract(document, CONTEXT) for document in documents)
    return [record for document in documents for record in adapter.extract(document, CONTEXT)]


def facilities(*rows: dict[str, str], **options):
    return read(facility_list("hibari-facilities", "ひばり市「公共施設一覧」", PAGE, CSV_URL, **options), *rows)


def childcare(*rows: dict[str, str], **options):
    return read(childcare_list("hibari-childcare", "ひばり市「子育て施設一覧」", PAGE, CSV_URL, **options), *rows)


def events(*rows: dict[str, str], **options):
    return read(event_list("hibari-events", "ひばり市「イベント一覧」", PAGE, CSV_URL, **options), *rows)


def event(**changes: str):
    [found] = events(NEW_EVENT | changes)
    return found


@pytest.mark.parametrize("row", [NEW_FACILITY, OLD_FACILITY], ids=["new edition", "old edition"])
def test_a_facility_is_read_from_both_editions_of_the_standard_with_the_same_result(row):
    [hall] = facilities(row)
    assert (hall.kind, hall.category_slug, hall.city_slug) == ("facility", "culture", "hibari")
    assert (hall.name, hall.address) == ("ひばり市民ホール", "ひばり市本町2-2-36")
    assert (hall.latitude, hall.longitude) == (35.546501, 139.439511)
    assert hall.hours_text == "9:00〜22:00"
    assert hall.closed_days_text == "第1・3月曜日（祝日の場合は翌日）"
    assert (hall.source_url, hall.official_url) == (PAGE, "https://hall.example.jp/")


@pytest.mark.parametrize("row", [NEW_CHILDCARE, OLD_CHILDCARE], ids=["new edition", "old edition"])
def test_a_childrens_center_is_read_from_both_editions_with_the_same_result(row):
    [center] = childcare(row)
    assert (center.kind, center.category_slug, center.city_slug) == ("facility", "childcare", "hibari")
    assert (center.name, center.address) == ("ひばり市子どもセンターまあち", "ひばり市中町1-31-22")
    assert center.hours_text == "10:00〜21:00"
    assert center.closed_days_text == "火曜日（祝日の場合は開館）、祝日の翌日、12月28日から1月4日"
    assert center.official_url == "https://maachi.example.jp/"


@pytest.mark.parametrize("row", [NEW_EVENT, OLD_EVENT], ids=["new edition", "old edition"])
def test_an_event_is_read_from_both_editions_with_the_same_result(row):
    [found] = events(row)
    assert (found.name, found.city_slug, found.venue_name) == ("星空観察会", "hibari", "ひばり市民ホール")
    assert found.address == "ひばり市本町2-2-36"
    assert (found.latitude, found.longitude) == (35.546501, 139.439511)
    [held] = found.occurrences
    assert (held.starts_on, held.ends_on, held.days_known) == (date(2027, 1, 15), date(2027, 1, 15), True)
    assert (held.start_time, held.end_time) == (time(18), time(19, 30))
    assert (found.is_free, found.fee_text) == (True, None)
    assert found.source_url == PAGE
    assert found.official_url == "https://www.city.hibari.example.jp/hoshi.html"
    assert found.application_url == "https://form.example.jp/event?id=1"


def test_an_event_has_no_category_yet_since_classify_events_gives_one_to_every_event_without():
    assert event().category_slug is None


@pytest.mark.parametrize(
    ("make", "row"), [(facility_list, NEW_FACILITY), (childcare_list, NEW_CHILDCARE), (event_list, NEW_EVENT)]
)
def test_people_phone_numbers_and_descriptions_are_dropped_before_the_document_is_stored(make, row):
    [document] = fetched(make("source", "一覧", PAGE, CSV_URL), row)
    assert document.content_type == "application/json"
    assert [word for word in ONLY_FOR_THE_CITY if word in document.body.decode()] == []


def test_a_phone_number_written_into_a_column_that_is_used_is_dropped_with_its_sentence():
    note = "10時に集合。詳しくは042-000-1234（青空）まで"
    [hall] = facilities(NEW_FACILITY | {"利用可能時間特記事項": note, "建物名等(方書)": "2階 042-000-1234"})
    assert (hall.hours_text, hall.closed_days_text) == ("9:00〜22:00（10時に集合）", None)
    assert hall.address == "ひばり市本町2-2-36"
    called = event(**{"場所名称": "青空宅 042-000-1234", "料金(基本)": "", "料金(詳細)": "500円 042-000-1234"})
    assert (called.venue_name, called.fee_text) == (None, None)


@pytest.mark.parametrize(
    "phone",
    ["TEL045-000-1234", "（電話 045 000 1234）", "　お問い合わせ先：０４５－０００－１２３４", "、a@example.jp"],
)
def test_a_contact_behind_a_name_or_an_address_is_cut_off_and_the_rest_is_kept(phone):
    [hall] = facilities(
        NEW_FACILITY | {"名称": f"ひばり市民ホール{phone}", "所在地_連結表記": f"ひばり市本町2-2-36{phone}"}
    )
    assert (hall.name, hall.address) == ("ひばり市民ホール", "ひばり市本町2-2-36")
    found = event(**{"イベント名": f"星空観察会{phone}", "所在地_連結標記": f"ひばり市本町2-2-36{phone}"})
    assert (found.name, found.address) == ("星空観察会", "ひばり市本町2-2-36")
    assert event(**{"場所名称": f"ひばり公園{phone}"}).venue_name is None


def test_a_new_area_needs_only_a_list_file_and_no_code_of_its_own_to_read_the_standard_files(tmp_path):
    save("lakeside", FLAT_FACTS, tmp_path)
    (tmp_path / "lakeside.py").write_text(LIST_FILE, encoding="utf-8")
    (tmp_path / "opendata.html").write_text(
        '<a href="082201_public_facility.csv">a</a><a href="084433_event_20270401.csv">b</a>', encoding="utf-8"
    )
    here = {"緯度": "36.08", "経度": "140.07"}
    hall = NEW_FACILITY | here | {"所在地_連結表記": "吾妻1-10-1", "所在地_市区町村": "", "地方公共団体名": ""}
    center = OLD_CHILDCARE | here | {"住所": "茨城県つくば市竹園3-19-2"}
    (tmp_path / "082201_public_facility.csv").write_bytes(table(hall, encoding="cp932"))
    (tmp_path / "preschool.csv").write_bytes(table(center))
    show = NEW_EVENT | here | {"開始日": "2100/1/1", "終了日": "", "所在地_連結標記": "阿見町中央1-1-1"}
    (tmp_path / "084433_event_20270401.csv").write_bytes(table(show))
    done = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", ASK, str(tmp_path)], env={"AREA": "lakeside"}, capture_output=True
    )
    assert done.returncode == 0, done.stderr.decode()
    assert [json.loads(line) for line in done.stdout.splitlines()] == [
        ["tsukuba-facilities", "ひばり市民ホール", "tsukuba", "つくば市吾妻1-10-1", 36.08],
        ["tsukuba-childcare", "ひばり市子どもセンターまあち", "tsukuba", "つくば市竹園3-19-2", 36.08],
        ["ami-events", "星空観察会", "ami", "阿見町中央1-1-1", 36.08],
    ]


def test_four_values_are_enough_and_the_rest_has_defaults():
    spec = facility_list("hibari-facilities", "ひばり市「公共施設一覧」", PAGE, "992011_public_facility").spec
    assert (spec.slug, spec.url, spec.license, spec.fetch_method) == ("hibari-facilities", PAGE, "CC BY 4.0", "csv")
    assert spec.attribution == "ひばり市「公共施設一覧」（CC BY 4.0）を加工して作成"
    assert spec.open_data and spec.commercial_use == "allowed" and not spec.permission_required
    assert spec.fetch_interval == timedelta(days=7)
    assert childcare_list("a", "b", PAGE, "c").spec.fetch_interval == timedelta(days=7)
    assert event_list("a", "b", PAGE, "c").spec.fetch_interval == timedelta(days=1)


def test_the_license_the_attribution_and_the_interval_can_be_given():
    changed = event_list("a", "b", PAGE, "c", license="CC BY 2.1 JP", fetch_interval=timedelta(days=3)).spec
    assert (changed.attribution, changed.fetch_interval) == ("b（CC BY 2.1 JP）を加工して作成", timedelta(days=3))
    assert event_list("a", "b", PAGE, "c", attribution="出典はb").spec.attribution == "出典はb"


def test_the_file_is_looked_for_on_the_page_when_its_name_is_given_instead_of_an_address():
    newest = "https://www.city.hibari.example.jp/files/992011_public_facility_20260401.csv"
    html = f'<a href="/files/992011_public_facility_20250401.csv">旧</a><a href="{newest}">新</a>'
    pages = {PAGE: html.encode(), newest: table(NEW_FACILITY)}
    adapter = facility_list("hibari-facilities", "一覧", PAGE, "992011_public_facility")
    [hall] = read(adapter, pages=pages)
    assert hall.name == "ひばり市民ホール"
    assert hall.source_url == PAGE


@pytest.mark.parametrize("label", ["所在地_連結表記", "所在地_連結標記", "所在地_連結表示", "住所"])
def test_the_address_is_found_under_every_name_the_cities_give_its_column(label):
    row = {name: value for name, value in NEW_FACILITY.items() if name != "所在地_連結表記"}
    assert facilities(row | {label: "ひばり市本町2-2-36"})[0].address == "ひばり市本町2-2-36"


@pytest.mark.parametrize(
    ("address", "city", "expected"),
    [
        ("みさき町浜1-1", None, ("misaki", "みさき町浜1-1")),
        ("青空県みなと市中央区港1-1", None, ("minato-chuo", "みなと市中央区港1-1")),
        ("原町田6-8-1", "hibari", ("hibari", "ひばり市原町田6-8-1")),
        ("古市場町1-1", "hibari", ("hibari", "ひばり市古市場町1-1")),
        ("青空県原町田6-8-1", "hibari", ("hibari", "ひばり市原町田6-8-1")),
        ("東区港2-1", "minato", ("minato-higashi", "みなと市東区港2-1")),
        ("港2-1", "minato", ("minato", "みなと市港2-1")),
        ("港2-1", "minato-higashi", ("minato-higashi", "みなと市東区港2-1")),
        ("東区港2-1", "minato-higashi", ("minato-higashi", "みなと市東区港2-1")),
        ("〒999-0001 青空県ひばり市本町1-1", None, ("hibari", "ひばり市本町1-1")),
    ],
)
def test_an_address_without_the_name_of_the_city_is_read_as_one_in_the_city_given(address, city, expected):
    row = NEW_FACILITY | {"地方公共団体名": "", "所在地_市区町村": "", "所在地_連結表記": address}
    [hall] = facilities(row, city=city)
    assert (hall.city_slug, hall.address) == expected


def test_the_columns_that_name_the_city_do_without_being_given_one():
    [hall] = facilities(OLD_FACILITY | {"住所": "本町2-2-36"})
    assert (hall.city_slug, hall.address) == ("hibari", "ひばり市本町2-2-36")
    assert event(**{"所在地_連結標記": "本町2-2-36"}).city_slug == "hibari"


@pytest.mark.parametrize("address", ["世田谷区玉堤1-28-1", "東京都港区芝1-1", "となり市本町1-1", "となり郡はずれ町1-1"])
def test_an_address_in_another_city_is_left_out_even_when_the_list_belongs_to_a_city_of_the_area(address):
    elsewhere = NEW_FACILITY | {"名称": "山の家ホール", "所在地_市区町村": "", "所在地_連結表記": address}
    assert [hall.name for hall in facilities(NEW_FACILITY, elsewhere, city="hibari")] == ["ひばり市民ホール"]


def test_the_column_for_the_city_of_the_address_decides_when_the_address_does_not():
    elsewhere = NEW_FACILITY | {"名称": "山の家ホール", "所在地_市区町村": "はずれ町", "所在地_連結表記": "山1-1"}
    assert [hall.name for hall in facilities(NEW_FACILITY, elsewhere, city="hibari")] == ["ひばり市民ホール"]


def test_an_address_split_over_columns_is_joined_unless_a_spreadsheet_turned_the_number_into_a_date():
    row = NEW_FACILITY | {"所在地_連結表記": "", "所在地_町字": "本町2丁目", "所在地_番地以下": "2-36"}
    assert facilities(row)[0].address == "ひばり市本町2丁目2-36"
    for broken in ("2月22日", "Apr-81", "7-Jan"):
        assert facilities(row | {"所在地_番地以下": broken})[0].address == "ひばり市本町2丁目"


def test_the_name_of_the_building_follows_the_address_once():
    building = {"建物名等(方書)": "そらビル3階"}
    assert facilities(NEW_FACILITY | building)[0].address == "ひばり市本町2-2-36 そらビル3階"
    written = building | {"所在地_連結表記": "ひばり市本町2-2-36 そらビル3階"}
    assert facilities(NEW_FACILITY | written)[0].address == "ひばり市本町2-2-36 そらビル3階"


def test_a_list_wholly_outside_the_area_or_without_a_usable_row_is_an_error():
    with pytest.raises(LookupError, match="市と区"):
        facilities(NEW_FACILITY | {"所在地_連結表記": "世田谷区玉堤1-28-1"})
    with pytest.raises(LookupError, match="載せる"):
        facilities(NEW_FACILITY | {"名称": "ひばり市役所"})
    with pytest.raises(LookupError, match="載せる"):
        childcare(NEW_CHILDCARE | {"種別": "認可公立保育所", "名称": "ひばり保育園"})
    with pytest.raises(LookupError, match="載せる"):
        events(NEW_EVENT | {"開始日": "2026/12/30", "終了日": "2026/12/30"})


def test_a_file_without_the_columns_of_the_standard_is_an_error_that_names_them():
    with pytest.raises(LookupError, match="所在地_連結表記"):
        facilities({"名称": "ひばり市民ホール"})
    with pytest.raises(LookupError, match="名称"):
        facilities({"住所": "ひばり市本町1-1"})
    with pytest.raises(LookupError, match="開始日"):
        events({"イベント名": "星空観察会", "住所": "ひばり市本町1-1"})


def test_a_city_that_is_not_of_this_area_is_told_when_the_source_is_read_and_not_when_the_list_is_loaded():
    adapter = facility_list("a", "b", PAGE, CSV_URL, city="atlantis")
    with pytest.raises(LookupError, match="atlantis"):
        fetched(adapter, NEW_FACILITY)


def test_a_place_is_known_by_its_area_and_name_and_never_by_its_number():
    first, second = NEW_FACILITY | {"ID": "1"}, NEW_FACILITY | {"ID": "2", "名称": "ひばり図書館"}
    before = {place.name: place.external_key for place in facilities(first, second)}
    after = facilities(second | {"ID": "1"}, first | {"ID": "9.92E+11"})
    assert {place.name: place.external_key for place in after} == before
    assert before["ひばり図書館"] == "hibari ひばり図書館"


def test_places_that_share_a_name_are_told_apart_by_address_and_a_repeated_row_is_read_once():
    park = NEW_FACILITY | {"名称": "第一児童公園"}
    other = park | {"所在地_連結表記": "ひばり市港1-1"}
    ward = park | {"所在地_連結表記": "みなと市東区港1-1"}
    keys = [place.external_key for place in facilities(park, park, other, ward)]
    assert keys == [
        "hibari 第一児童公園 ひばり市本町2-2-36",
        "hibari 第一児童公園 ひばり市港1-1",
        "minato-higashi 第一児童公園",
    ]


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("中央図書館", "library"),
        ("国際版画美術館", "museum"),
        ("ひばり市考古資料館", "museum"),
        ("青少年科学館", "museum"),
        ("市立総合体育館", "sports"),
        ("中央公園テニスコート", "sports"),
        ("小山上沼グラウンド", "sports"),
        ("ひばり市民ホール", "culture"),
        ("文化センター", "culture"),
        ("スポーツ・文化総合センター", "culture"),
        ("アートセンター", "culture"),
        ("教育文化会館", "community-center"),
        ("平和館", "museum"),
        ("公文書館", "other"),
        ("余熱利用市民施設", "sports"),
        ("国際交流センター", "culture"),
        ("本町公民館", "community-center"),
        ("市総合自治会館", "community-center"),
        ("成瀬コミュニティセンター", "community-center"),
        ("南市民センター", "community-center"),
        ("生涯学習センター", "community-center"),
        ("男女平等推進センター", "community-center"),
        ("野津田公園", "park"),
        ("さいわい緑道（旧河原町緑道）", "park"),
        ("ひばり動物園", "leisure"),
        ("道の駅ひばり", "tourist"),
        ("ひばり市役所", None),
        ("ひばり市役所駐車場", None),
        ("本町公民館駐車場", None),
        ("市立第一小学校体育館", None),
        ("本町保育園", None),
        ("公園管理事務所", None),
        ("土木・公園サービスセンター", None),
        ("高齢者支援センター", None),
        ("ひばり市民病院", None),
        ("南消防署", None),
        ("第一児童館", None),
        ("本町集会所", None),
        ("本町自治会館", None),
    ],
)
def test_the_name_tells_the_category_and_a_place_no_visitor_goes_to_has_none(name, category):
    found = {place.name: place for place in facilities(NEW_FACILITY, NEW_FACILITY | {"名称": name})}
    assert (found[name].category_slug if name in found else None) == category
    if name in found:
        spot = category in ("park", "museum", "leisure", "tourist")
        assert found[name].kind == ("spot" if spot else "facility")


def test_the_code_for_the_kind_of_place_overrules_the_name_for_parks():
    garden = NEW_FACILITY | {"名称": "ひばりばら苑", "POIコード": "1003"}
    office = NEW_FACILITY | {"名称": "緑地", "POIコード": "1399"}
    assert [(place.name, place.category_slug) for place in facilities(garden, office)] == [("ひばりばら苑", "park")]


def test_rules_of_the_area_come_before_the_ready_made_ones_and_may_leave_a_place_out():
    rows = [NEW_FACILITY | {"名称": name} for name in ("第一児童館", "そらの駅", "中央公園", "ひばり図書館")]
    rules = [("childcare", "児童館"), ("leisure", "そらの駅"), (None, "公園")]
    found = {place.name: place.category_slug for place in facilities(*rows, categories=rules)}
    assert found == {"第一児童館": "childcare", "そらの駅": "leisure", "ひばり図書館": "library"}


def test_a_facility_with_neither_hours_nor_closing_days_is_left_out_even_with_a_page_since_it_may_be_shut():
    silent = NEW_FACILITY | {"利用可能曜日": "", "開始時間": "", "終了時間": "", "利用可能時間特記事項": ""}
    shut, days, park = silent | {"名称": "旧公民館"}, silent | {"名称": "新公民館"}, silent | {"名称": "中央公園"}
    found = facilities(shut, days | {"利用可能曜日": "月火水木金"}, park)
    assert {place.name for place in found} == {"新公民館", "中央公園"}


@pytest.mark.parametrize(
    ("days", "opens", "closes", "note", "hours", "closed"),
    [
        ("火水木金土日", "9:00:00", "17:00:00", "", "9:00〜17:00", "月曜日"),
        ("月・火・水・木・金", "9時", "17時30分", "", "9:00〜17:30", "土・日曜日"),
        ("月曜日,火曜日,水曜日,木曜日,金曜日,土曜日", "9:00", "17:00", "", "9:00〜17:00", "日曜日"),
        ("月火水木金土日祝", "9:00", "17:00", "", "9:00〜17:00", None),
        ("不定期", "9:00", "17:00", "", "9:00〜17:00（利用できる日は不定期）", None),
        ("", "0:00:00", "23:59:00", "", "24時間", None),
        ("", "00:00", "24:00", "", "24時間", None),
        ("", "", "", "【開館時間】9:00～17:00【休館日】月曜日、年末年始", "9:00〜17:00", "月曜日、年末年始"),
        (
            "火水木金土日",
            "10:00:00",
            "20:00:00",
            "【休館日】月曜日（ただし、祝休日にあたる場合は開館）",
            "10:00〜20:00",
            "月曜日（祝日の場合は開館）",
        ),
        (
            "月火水木金土日",
            "9:00:00",
            "22:00:00",
            "【休館日】第2火曜日、年末年始（12月29日～1月3日）",
            "9:00〜22:00",
            "第2火曜日、年末年始（12月29日〜1月3日）",
        ),
        (
            "月火水木金土日",
            "6:00:00",
            "18:00:00",
            "【利用時間】6月から8月は19:00まで開園",
            "6:00〜18:00（6月から8月は19:00まで開園）",
            None,
        ),
        (
            "月火水木金土日",
            "9:00:00",
            "21:00:00",
            "【利用時間・料金】平日17時～21時及び土日祝日は有料",
            "9:00〜21:00（平日17時〜21時及び土日祝日は有料）",
            None,
        ),
        ("火水木金土日", "9:00", "17:00", f"【利用時間】{'部屋により異なる' * 9}", None, "月曜日"),
        ("火水木金土日", "", "", "【利用時間】夏は19:00まで", None, "月曜日"),
        ("", "9:00", "17:00", "定休日：水曜日", "9:00〜17:00", "水曜日"),
        ("", "9:00", "17:00", "【閉鎖日】12月29日～1月3日", "9:00〜17:00", "12月29日〜1月3日"),
        ("月～金", "9:00", "17:00", "", "9:00〜17:00", "土・日曜日"),
        ("月曜～金曜", "9:00", "17:00", "", "9:00〜17:00", "土・日曜日"),
        ("火曜日から日曜日", "9:00", "17:00", "", "9:00〜17:00", "月曜日"),
        ("土-月", "9:00", "17:00", "", "9:00〜17:00", "火・水・木・金曜日"),
        ("平日", "9:00", "17:00", "", "9:00〜17:00", "土・日曜日"),
        ("平日・土", "9:00", "17:00", "", "9:00〜17:00", "日曜日"),
        ("毎日", "9:00", "17:00", "", "9:00〜17:00", None),
        ("第2・第4土曜日", "9:00", "17:00", "", "9:00〜17:00（利用できる日は第2・第4土曜日）", None),
        ("", "9:00 AM", "5:00 PM", "", "9:00〜17:00", None),
        ("", "9:00", "17:00", "【夏季利用時間】9:00～19:00", "9:00〜17:00（夏季利用時間は9:00〜19:00）", None),
        ("", "8:30", "17:00", "【電話受付時間】8:30～12:00", "8:30〜17:00（電話受付時間は8:30〜12:00）", None),
        ("", "9:00", "17:00", "【受付時間】9:00～16:30", "9:00〜17:00（受付時間は9:00〜16:30）", None),
        ("", "", "", "【開館時間】9:00～19:00（土日は17:00まで）", "9:00〜19:00（土日は17:00まで）", None),
        ("", "", "", "【開館時間】9:00～19:00、土日は17:00まで", "9:00〜19:00（土日は17:00まで）", None),
        ("", "", "", "【開館時間】9:00～19:00（土日は9:00～17:00）", "9:00〜19:00（土日は9:00〜17:00）", None),
    ],
)
def test_hours_and_closing_days_are_read_from_the_ways_cities_write_them(days, opens, closes, note, hours, closed):
    row = {"利用可能曜日": days, "開始時間": opens, "終了時間": closes, "利用可能時間特記事項": note}
    [hall] = facilities(NEW_FACILITY | row)
    assert (hall.hours_text, hall.closed_days_text) == (hours, closed)


def test_a_position_shared_by_places_in_one_building_is_used_however_the_building_is_written():
    floors = [
        NEW_FACILITY | {"所在地_連結表記": "ひばり市本町2-2-36　そらビル地下2階"},
        NEW_FACILITY | {"名称": "本町公民館", "所在地_連結表記": "青空県ひばり市本町２－２－３６そらタワー1階"},
        NEW_FACILITY | {"名称": "本町図書館", "建物名等(方書)": "3階"},
    ]
    assert [place.latitude for place in facilities(*floors)] == [35.546501] * 3


def test_a_position_shared_by_different_addresses_or_outside_the_area_is_not_used():
    same = NEW_FACILITY | {"名称": "本町公民館", "所在地_連結表記": "ひばり市港9-9"}
    assert [place.latitude for place in facilities(NEW_FACILITY, same)] == [None, None]
    parks = [NEW_FACILITY | {"名称": f"{town}公園", "所在地_連結表記": f"ひばり市{town}地内"} for town in ("港", "山")]
    assert [place.latitude for place in facilities(*parks)] == [None, None]
    assert facilities(NEW_FACILITY | {"緯度": "43.06", "経度": "141.34"})[0].latitude is None


@pytest.mark.parametrize(
    ("kind", "name", "listed"),
    [
        ("児童館", "南大谷子どもクラブ", True),
        ("地域子育て支援センター", "すくすく", True),
        ("", "つどいの広場ぽかぽか", True),
        ("その他", "ひばり子育てひろば", True),
        ("その他", "つながり保育園・ひばり", False),
        ("その他", "ひだまり保育室", False),
        ("認可公立保育所", "本町児童館分園", False),
        ("認定こども園（幼保連携型）", "ひばり自然幼稚園", False),
        ("私立幼稚園", "相原幼稚園", False),
        ("放課後児童クラブ", "中央学童保育クラブ", False),
        ("病児保育施設", "子育て支援センター内病児室", False),
    ],
)
def test_only_places_a_family_can_drop_in_to_are_listed_and_not_places_a_child_is_enrolled_in(kind, name, listed):
    found = childcare(NEW_CHILDCARE, NEW_CHILDCARE | {"種別": kind, "名称": name})
    assert (name in [center.name for center in found]) is listed


def test_other_kinds_of_childcare_can_be_added_by_the_words_of_the_kind_or_the_name():
    nursery = NEW_CHILDCARE | {"種別": "認可公立保育所", "名称": "ひばり保育園"}
    toys = NEW_CHILDCARE | {"種別": "その他", "名称": "おもちゃ図書館"}
    names = {center.name for center in childcare(NEW_CHILDCARE, nursery, toys, also="おもちゃ|公立保育所")}
    assert names == {"ひばり市子どもセンターまあち", "ひばり保育園", "おもちゃ図書館"}


def test_a_childcare_place_needs_no_hours_since_the_name_and_the_address_are_what_a_family_looks_for():
    silent = {"利用可能曜日": "", "開始時間": "", "終了時間": "", "利用可能日時特記事項": "", "URL": ""}
    assert childcare(NEW_CHILDCARE | silent)[0].hours_text is None


@pytest.mark.parametrize(
    "written",
    [
        "2027-01-15",
        "2027/1/15",
        "2027/01/15 0:00:00",
        "2027-01-15T00:00:00",
        "2027.1.15",
        "20270115",
        "2027年1月15日",
        "2027年1月15日（金）",
        "令和9年1月15日",
        "R9.1.15",
        "２０２７／１／１５",
    ],
)
def test_a_date_is_read_in_every_way_the_cities_write_it(written):
    assert event(開始日=written, 終了日=written).occurrences[0].starts_on == date(2027, 1, 15)


@pytest.mark.parametrize("written", ["", "未定", "1月中旬", "2027/2/30", "2027/1/15～2027/1/17", "2027年1月"])
def test_an_event_whose_date_is_missing_or_cannot_be_read_as_one_day_is_left_out(written):
    assert [found.name for found in events(NEW_EVENT, NEW_EVENT | {"イベント名": "別の会", "開始日": written})] == [
        "星空観察会"
    ]


def test_an_unread_or_earlier_last_day_leaves_the_event_out_and_an_empty_one_means_a_single_day():
    assert event(終了日="").occurrences[0].ends_on == date(2027, 1, 15)
    for wrong in ("未定", "2027/1/14"):
        assert len(events(NEW_EVENT, NEW_EVENT | {"イベント名": "別の会", "終了日": wrong})) == 1


@pytest.mark.parametrize(
    ("note", "known"),
    [
        ("", False),
        ("毎週火曜日", False),
        ("受付開始　午前9時", False),
        ("期間中毎日開催", True),
        ("会期中は連日開催", True),
        ("毎日（月曜日を除く）", False),
        ("毎日開催、月曜休館", False),
    ],
)
def test_a_period_is_only_a_period_unless_the_row_says_the_event_is_held_every_day(note, known):
    [held] = event(終了日="2027/3/15", 開始日時特記事項=note).occurrences
    assert (held.starts_on, held.ends_on, held.days_known) == (date(2027, 1, 15), date(2027, 3, 15), known)
    assert (held.start_time, held.end_time) == (time(18), time(19, 30))


@pytest.mark.parametrize(
    ("begin", "end", "expected"),
    [
        ("9:00:00", "17:00:00", (time(9), time(17))),
        ("午後6時", "午後7時30分", (time(18), time(19, 30))),
        ("18:00", "", (time(18), None)),
        ("18:00", "24:00", (time(18), None)),
        ("18:00", "17:00", (time(18), None)),
        ("0:00", "23:59", (None, None)),
        ("0:00", "0:00", (None, None)),
        ("未定", "未定", (None, None)),
        ("1:00 PM", "3:30 p.m.", (time(13), time(15, 30))),
        ("AM 10:00", "PM 1:00", (time(10), time(13))),
        ("", "17:00", (None, None)),
    ],
)
def test_times_are_kept_only_when_they_say_when_the_event_begins(begin, end, expected):
    [held] = event(開始時間=begin, 終了時間=end).occurrences
    assert (held.start_time, held.end_time) == expected


@pytest.mark.parametrize(
    ("basic", "detail", "kind", "expected"),
    [
        ("0", "", "", (True, None)),
        ("", "", "無料", (True, None)),
        ("", "無料", "", (True, None)),
        ("1500", "", "有料", (False, "1,500円")),
        ("1500円", "", "", (False, "1,500円")),
        ("1500", "大人1500円、子供500円", "", (False, "大人1500円、子供500円")),
        ("0", "教材費500円", "", (None, "無料。教材費500円")),
        ("0", "", "有料", (None, None)),
        ("0", "一般", "有料", (None, None)),
        ("0", "要問合せ", "有料", (None, None)),
        ("0", "無料", "有料", (None, None)),
        ("0", "一般500円", "有料", (False, "一般500円")),
        ("", "", "有料", (False, "有料")),
        ("", "", "", (None, None)),
    ],
)
def test_the_fee_is_read_from_the_amount_the_details_and_the_kind_of_fee(basic, detail, kind, expected):
    found = event(**{"料金(基本)": basic, "料金(詳細)": detail, "料金種別": kind})
    assert (found.is_free, found.fee_text) == expected


def test_rows_for_the_dates_of_one_event_become_one_event_with_those_dates():
    dates = [NEW_EVENT | {"ID": str(day), "開始日": f"2027/{day}/5", "終了日": f"2027/{day}/5"} for day in (3, 1, 2)]
    [found] = events(*dates)
    assert [held.starts_on.month for held in found.occurrences] == [1, 2, 3]
    assert found.external_key == "hibari 星空観察会 ひばり市民ホール"


def test_a_date_at_the_head_of_the_title_does_not_split_an_event():
    titles = ("【1/15開催】星空観察会", "【2/15】星空観察会", "【3/15（月）】星空観察会")
    rows = [
        NEW_EVENT | {"イベント名": title, "開始日": f"2027/{month}/15", "終了日": ""}
        for month, title in enumerate(titles, 1)
    ]
    [found] = events(*rows)
    assert (found.name, len(found.occurrences)) == ("星空観察会", 3)


def test_facts_on_which_the_dates_of_one_event_differ_are_left_unknown():
    later = NEW_EVENT | {"開始日": "2027/2/15", "終了日": "2027/2/15", "料金(基本)": "500", "参加申込方法": "窓口"}
    [found] = events(NEW_EVENT, later | {"URL": "https://www.city.hibari.example.jp/hoshi2.html"})
    assert (found.is_free, found.fee_text, found.official_url) == (None, None, None)
    assert found.application_url is None
    assert found.address == "ひばり市本町2-2-36"


def test_the_same_title_at_another_venue_is_another_event():
    other = NEW_EVENT | {"場所名称": "本町公民館", "所在地_連結標記": "ひばり市港1-1"}
    assert len({found.external_key for found in events(NEW_EVENT, other)}) == 2


def test_a_cancelled_event_keeps_its_name_and_key_and_a_cancelled_date_of_several_is_dropped():
    off = NEW_EVENT | {"イベント名": "【中止】星空観察会"}
    [cancelled] = events(off)
    assert (cancelled.name, cancelled.event_status) == ("星空観察会", "cancelled")
    assert cancelled.external_key == event().external_key
    later = NEW_EVENT | {"開始日": "2027/2/15", "終了日": "2027/2/15"}
    [found] = events(off, later)
    assert (found.event_status, [held.starts_on.month for held in found.occurrences]) == ("unknown", [2])


def test_the_column_for_the_state_tells_a_cancelled_or_postponed_event():
    assert event(状態="中止").event_status == "cancelled"
    assert event(状態="延期").event_status == "postponed"
    assert event(状態="開催中止").event_status == "cancelled"
    assert event(状態="開催予定").event_status == "unknown"


@pytest.mark.parametrize("state", ["一部中止", "雨天中止", "雨天延期", "中止の場合あり"])
def test_an_event_that_is_called_off_only_in_part_or_only_in_the_rain_is_still_held(state):
    assert event(状態=state).event_status == "unknown"


@pytest.mark.parametrize("name", ["年末年始休館のお知らせ", "乳幼児健診", "ボランティア募集"])
def test_notices_are_not_events(name):
    assert [found.name for found in events(NEW_EVENT, NEW_EVENT | {"イベント名": name})] == ["星空観察会"]


def test_an_online_event_is_left_out_and_one_without_an_address_belongs_to_the_city_that_lists_it():
    nowhere = {"所在地_連結標記": "", "緯度": "", "経度": ""}
    online = [
        NEW_EVENT | nowhere | {"イベント名": "オンライン講座"},
        NEW_EVENT | nowhere | {"イベント名": "夜の講座", "場所名称": "Zoom"},
        NEW_EVENT | nowhere | {"イベント名": "朝の講座", "Web開催": "有"},
    ]
    [found] = events(NEW_EVENT | nowhere, *online)
    assert (found.name, found.city_slug, found.address) == ("星空観察会", "hibari", None)


def test_an_event_in_another_city_is_left_out():
    trip = NEW_EVENT | {"イベント名": "大学見学", "所在地_連結標記": "世田谷区玉堤1-28-1"}
    town_only = NEW_EVENT | {"イベント名": "山登り", "所在地_連結標記": "", "所在地_市区町村": "はずれ町"}
    assert [found.name for found in events(NEW_EVENT, trip, town_only, city="hibari")] == ["星空観察会"]


def test_the_audience_is_kept_so_that_events_for_children_can_be_classified():
    assert event(対象者="小学生、中学生").audiences == ["小学生", "中学生"]
    assert event(対象者="申込みは042-000-1234へ").audiences == []


def test_the_page_of_the_event_is_the_url_and_otherwise_the_content_url():
    assert event(URL="", コンテンツURL="https://a.example.jp/").official_url == "https://a.example.jp/"
    assert event(参加申込方法="電話で申込み").application_url is None
    assert event(参加申込方法="窓口", 申込URL="https://b.example.jp/").application_url == "https://b.example.jp/"


def test_ended_events_are_not_stored_and_dates_that_pass_before_the_next_reading_are_not_shown():
    ended = NEW_EVENT | {"イベント名": "去年の会", "開始日": "2026/12/1", "終了日": "2026/12/30"}
    running = NEW_EVENT | {"イベント名": "展示会", "開始日": "2026/12/1", "終了日": "2026/12/31"}
    adapter = event_list("a", "b", PAGE, CSV_URL)
    [document] = fetched(adapter, NEW_EVENT, ended, running)
    assert [facts["name"] for facts in json.loads(document.body)] == ["展示会", "星空観察会"]
    tomorrow = ExtractContext(today=TODAY + timedelta(days=1))
    assert [found.name for found in adapter.extract(document, tomorrow)] == ["星空観察会"]


def test_the_stored_body_does_not_change_when_the_city_only_moves_the_rows_around():
    adapter = event_list("a", "b", PAGE, CSV_URL)
    other = NEW_EVENT | {"イベント名": "朝市", "開始日": "2027/1/20", "終了日": ""}
    [first], [second] = fetched(adapter, NEW_EVENT, other), fetched(adapter, other, NEW_EVENT)
    assert first.body == second.body
