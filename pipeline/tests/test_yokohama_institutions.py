import re
from collections.abc import Mapping
from datetime import date

import httpx
import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.yokohama_events import FAILURES_BEFORE_STOPPING, SITE, list_url
from info_pipeline.adapters.yokohama_facilities import PLAYROOMS_PAGE
from info_pipeline.adapters.yokohama_institutions import (
    CENTRES_LIST,
    YOKOHAMA_INSTITUTIONS,
    YokohamaInstitutionsAdapter,
    category_of,
    centre_names,
    closed_days,
    full_address,
    opening_hours,
    outline,
    place_name,
)
from info_pipeline.http import FetchResult
from tests.test_yokohama_facilities import CENTRE, table

TODAY = date(2026, 12, 30)
CONTEXT = ExtractContext(today=TODAY)
CSV_URL = PLAYROOMS_PAGE.replace("playroom.html", "playroom.files/0022_20250120.csv")
LIST_URL = list_url(date(2025, 12, 30), None, 0)
CENTRES = """<table><tr><th>センター名称</th><th>住所</th><th>電話</th></tr>
<tr><td><a href="center.php?d=c00100">みほん地区センター</a></td><td>鶴見区生麦4-6-37</td><td>000-0000-0000</td></tr>
<tr><td><a href="center.php?d=c00200">横浜市見本町地区センター</a></td><td>青葉区あざみ野2-3-2</td><td>000</td></tr>
</table>"""
CENTRE_PAGE = """<table>
<tr><th>住所</th><td>〒225-0011 青葉区あざみ野2-3-2</td></tr><tr><th>電話</th><td>000-0000-0000</td></tr>
<tr><th>ホームページ</th><td><a href="https://example.com/mihon">ホームページ</a></td></tr>
<tr><th>アクセス方法</th><td>みほん駅 徒歩3分</td></tr>
<tr><th>利用時間</th><td>9:00～21:00（日曜・祝日は9:00～17:00）。詳しくはお問い合わせください。</td></tr>
<tr><th>駐車場</th><td>身障者用駐車場（1台）</td></tr>
<tr><th>定期点検日・休館日</th><td>毎月第3月曜（祝日の場合は翌平日）、年末年始（12/28～1/4）</td></tr></table>
<table><tr><th>会議室１</th><td>540円/3時間</td></tr></table>"""
PLAZA_PAGE = """<h2>みほん地域ケアプラザ</h2><table>
<tr><th>住所</th><td>〒245-0063 戸塚区原宿4-36-1 <a href="http://maps.google.com/maps?daddr=x">みほん地域ケアプラザまでの行き方を検索</a></td></tr>
<tr><th>TEL</th><td>000-0000-0000</td></tr>
<tr><th>施設ホームページ</th><td><a href="https://example.com/plaza">「みほん地域ケアプラザ」ホームページへ</a></td></tr>
<tr><th>施設概要</th><td>◆開館時間:<br>月曜日～土曜日 9時～21時<br>日曜日・祝日 9時～17時<br>
◆休館日:毎月第2月曜日(施設点検日)。この日が祝日の場合はその翌日。年末年始休館日は12月28日～1月4日<br>
館長の見本です</td></tr></table>
<iframe src="https://maps.google.co.jp/maps?z=15&amp;ll=35.4014,139.5195&amp;iwloc=J"></iframe>"""


def entry(event_id: str, institution: str, name: str) -> str:
    return f"""<li><a href="event_detail.html?id={event_id}">催し</a> 開催期間: 2027年1月9日(土)
    場所: <a href="institution_detail.html?id={institution}">{name}</a>
    (<a href="/common/event2/totsuka/index.html">戸塚区</a>)</li>"""


def listing(*entries: str) -> str:
    return f"<p>{len(entries)}件ヒットしました（1番～{len(entries)}番を表示）</p><ul>{''.join(entries)}</ul>"


def pages(*entries: str, **more: str | Exception) -> dict[str, str | bytes | Exception]:
    return {
        PLAYROOMS_PAGE: '<a href="playroom.files/0022_20250120.csv">オープンデータ</a>',
        CSV_URL: table(CENTRE),
        CENTRES_LIST: CENTRES,
        LIST_URL: listing(*entries),
        CENTRES_LIST.replace("all.php", "center.php?d=c00200"): CENTRE_PAGE,
        **{f"{SITE}institution_detail.html?id={number.lstrip('_')}": page for number, page in more.items()},
    }


class Pages:
    def __init__(self, found: Mapping[str, str | bytes | Exception]) -> None:
        self.found = found

    def get(self, url: str) -> FetchResult:
        page = self.found[url]
        if isinstance(page, Exception):
            raise page
        return FetchResult(url, 200, "text/html", page if isinstance(page, bytes) else page.encode())


def read(found: Mapping[str, str | bytes | Exception], known: Mapping[str, str] | None = None):
    adapter = YokohamaInstitutionsAdapter(YOKOHAMA_INSTITUTIONS.spec, today=lambda: TODAY)
    adapter = adapter.with_known_places(known) if known else adapter
    documents = adapter.fetch(Pages(found))
    return documents, [record for document in documents for record in adapter.extract(document, CONTEXT)]


def test_every_district_centre_comes_from_the_citys_own_list_except_those_in_the_playroom_open_data():
    _, records = read(pages(entry("1", "446", "みほん地区センター"), entry("2", "447", "見本町地区センター")))
    assert [(record.external_key, record.name) for record in records] == [("center:c00200", "見本町地区センター")]


def test_a_district_centre_page_gives_hours_closed_days_access_and_site():
    _, (record,) = read(pages(entry("1", "446", "みほん地区センター")))
    assert (record.address, record.city_slug) == ("横浜市青葉区あざみ野2-3-2", "yokohama-aoba")
    assert record.hours_text == "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"
    assert record.closed_days_text == "第3月曜日（祝日の場合は翌平日）、年末年始（12月28日〜1月4日）"
    assert (record.access_text, record.official_url) == ("みほん駅 徒歩3分", "https://example.com/mihon")
    assert (record.latitude, record.amenities) == (None, {})


def test_other_venues_of_the_past_year_are_read_from_their_own_page_once():
    documents, records = read(
        pages(entry("1", "453", "みほん地域ケアプラザ"), entry("2", "453", "みほん地域ケアプラザ"), _453=PLAZA_PAGE)
    )
    record = records[-1]
    assert (len(documents), record.external_key, record.category_slug) == (2, "453", "community-center")
    assert (record.address, record.latitude, record.longitude) == ("横浜市戸塚区原宿4-36-1", 35.4014, 139.5195)
    assert record.hours_text == "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"
    assert record.closed_days_text == "第2月曜日（祝日の場合は翌日）、年末年始（12月28日〜1月4日）"
    assert record.official_url == "https://example.com/plaza"
    text = documents[-1].body.decode()
    assert not any(word in text for word in ("000-0000", "館長", "TEL"))


def test_a_page_that_failed_is_reported_and_the_other_places_stay():
    documents, records = read(
        pages(
            entry("1", "453", "みほん地域ケアプラザ"),
            entry("2", "99", "見本ホール"),
            _453=RuntimeError(),
            _99="<p></p>",
        )
    )
    assert [record.external_key for record in records] == ["center:c00200"]
    assert len(documents.failures) == 2


CENTRE_URL = CENTRES_LIST.replace("all.php", "center.php?d=c00200")
PLAZAS = [entry(str(n), str(n), f"第{n}みほん地域ケアプラザ") for n in range(500, 508)]


def test_a_place_page_that_failed_is_one_page_and_a_failed_list_page_or_a_stop_is_not():
    documents, _ = read(
        pages(*PLAZAS, **{f"_{n}": "<p>作り直し中</p>" if n % 2 else RuntimeError("503") for n in range(500, 508)})
    )
    assert [failure.one_page for failure in documents.failures] == [True] * FAILURES_BEFORE_STOPPING + [False]


def test_places_whose_page_gives_no_address_fail_one_by_one_and_do_not_stop_the_reading():
    empty = PLAZA_PAGE.replace("〒245-0063 戸塚区原宿4-36-1", "準備中")
    found = pages(*PLAZAS, **{f"_{n}": empty for n in range(500, 507)}, _507=PLAZA_PAGE)
    documents, records = read(found)
    assert [record.external_key for record in records] == ["center:c00200", "507"]
    assert [failure.one_page for failure in documents.failures] == [True] * 7


def answered(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", f"{SITE}institution_detail.html?id=453")
    return httpx.HTTPStatusError(str(status), request=request, response=httpx.Response(status, request=request))


def test_a_place_already_on_the_site_is_read_from_its_own_page_while_it_has_no_event_on_the_list():
    documents, records = read(
        pages(entry("1", "446", "みほん地区センター"), _453=PLAZA_PAGE), {"453": "みほん地域ケアプラザ"}
    )
    assert [record.external_key for record in records] == ["center:c00200", "453"]
    assert (records[-1].name, records[-1].address) == ("みほん地域ケアプラザ", "横浜市戸塚区原宿4-36-1")
    assert documents.failures == []


def test_a_place_on_both_the_site_and_the_list_is_read_once_under_the_name_on_the_list():
    found = pages(entry("1", "453", "みほん地域ケアプラザ"), _453=PLAZA_PAGE)
    _, records = read(found, {"453": "前の名前の地域ケアプラザ"})
    assert [(record.external_key, record.name) for record in records[1:]] == [("453", "みほん地域ケアプラザ")]


@pytest.mark.parametrize("page", [answered(404), answered(410), "<p>施設が見つかりません</p>"])
def test_a_place_off_the_list_whose_page_is_gone_counts_as_missing_and_not_as_a_page_that_failed(page):
    documents, records = read(
        pages(entry("1", "446", "みほん地区センター"), _453=page), {"453": "みほん地域ケアプラザ"}
    )
    assert [record.external_key for record in records] == ["center:c00200"]
    assert documents.failures == []


@pytest.mark.parametrize("page", [answered(503), answered(429), httpx.ReadTimeout("slow")])
def test_a_place_off_the_list_whose_page_did_not_answer_today_is_a_failed_page_so_it_is_not_taken_for_closed(page):
    documents, _ = read(pages(entry("1", "446", "みほん地区センター"), _453=page), {"453": "みほん地域ケアプラザ"})
    assert [failure.one_page for failure in documents.failures] == [True]


def test_a_place_on_the_site_is_let_go_once_another_list_or_source_has_it():
    known = {"center:c00200": "見本町地区センター", "446": "みほん地区センター", "1": "見本図書館"}
    documents, records = read(pages(entry("1", "446", "みほん地区センター")), known)
    assert [record.external_key for record in records] == ["center:c00200"]
    assert documents.failures == []


@pytest.mark.parametrize(
    "label", ["利用時間", "定期点検日・休館日", "アクセス方法", "駐車場", "ホームページ", "電話", "住所"]
)
def test_a_centre_page_without_one_of_its_facts_is_still_read_and_only_that_fact_is_missing(label):
    page = re.sub(rf"<tr><th>{label}</th>.*?</tr>", "", CENTRE_PAGE)
    assert page != CENTRE_PAGE
    documents, (record,) = read({**pages(entry("1", "446", "みほん地区センター")), CENTRE_URL: page})
    assert (documents.failures, record.address) == ([], "横浜市青葉区あざみ野2-3-2")
    assert (record.hours_text is None) == (label == "利用時間")


@pytest.mark.parametrize(
    ("said", "parking"),
    [
        ("無料駐車場20台", "yes"),
        ("無料 10台", "yes"),
        ("20台（1時間200円）", "yes"),
        ("あり（有料）", "yes"),
        ("有料（30分100円）", "yes"),
        ("23台（うち身障者用1台）", "yes"),
        ("身障者用1台、一般20台", "yes"),
        ("一般20台 身障者用1台", "yes"),
        ("施設の駐車場15台", "yes"),
        ("0台", "no"),
        ("なし", "no"),
        ("無", "no"),
        ("駐車場はありません", "no"),
        ("専用駐車場なし", "no"),
        ("どなたでも利用できます。20台", "yes"),
        ("駐車場なし（駐輪場あり）", "no"),
        ("なし。近隣のコインパーキング10台をご利用ください", "no"),
        ("身障者用駐車場（1台）", None),
        ("有料駐車場なし", None),
        ("近隣にコインパーキング10台あり", None),
        ("工事中のため使えません 20台", None),
        ("駐輪場20台", None),
        ("無料", None),
        ("", None),
    ],
)
def test_parking_is_said_only_when_the_place_itself_has_or_lacks_it(said, parking):
    page = CENTRE_PAGE.replace("身障者用駐車場（1台）", said)
    _, (record,) = read({**pages(entry("1", "446", "みほん地区センター")), CENTRE_URL: page})
    assert record.amenities.get("parking") == parking


def test_libraries_parks_and_offices_are_left_to_other_sources():
    _, records = read(
        pages(entry("1", "1", "見本図書館"), entry("2", "2", "みほん中央公園"), entry("3", "3", "見本区役所"))
    )
    assert len(records) == 1


def test_a_place_outside_the_city_is_dropped_without_an_error():
    page = PLAZA_PAGE.replace("戸塚区原宿4-36-1", "群馬県利根郡片品村1")
    documents, records = read(pages(entry("1", "453", "みほん高原の家"), _453=page))
    assert (len(records), documents.failures) == (1, [])


def test_nothing_is_read_when_the_playroom_table_cannot_be_read_so_no_centre_gets_two_pages():
    with pytest.raises(RuntimeError):
        read({**pages(entry("1", "446", "みほん地区センター")), CSV_URL: RuntimeError("503")})


def test_a_centre_list_without_centres_is_an_error():
    with pytest.raises(ValueError):
        read({**pages(entry("1", "446", "みほん地区センター")), CENTRES_LIST: "<p>移転しました</p>"})


@pytest.mark.parametrize(
    ("name", "centres"),
    [
        ("横浜市神大寺地区センター", {"神大寺地区センター"}),
        ("SAKAESTA(本郷地区センター)", {"本郷地区センター"}),
        ("磯子センター(磯子地区センター・喜楽荘)", {"磯子地区センター"}),
        ("美しが丘西地区センター", {"美しが丘西地区センター"}),
        ("並木地域ケアプラザ", set()),
    ],
)
def test_a_district_centre_is_recognised_under_its_other_spellings(name, centres):
    assert centre_names(name) == centres


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("磯子スポーツセンター", "sports"),
        ("川島町公園こどもログハウス", "childcare"),
        ("栄区民文化センター リリス", "culture"),
        ("都筑民家園", "culture"),
        ("柳町コミュニティハウス", "community-center"),
        ("都筑中央公園自然体験施設", "other"),
        ("老人福祉センターうらしま荘", "community-center"),
        ("福寿荘（横浜市中老人福祉センター）", "community-center"),
    ],
)
def test_a_place_is_put_in_a_category_by_its_name(name, slug):
    assert category_of(name) == slug


def test_a_misspelling_in_the_source_and_half_width_brackets_are_put_right():
    assert place_name("中本牧コミニュティハウス(分館)") == "中本牧コミュニティハウス（分館）"


def test_an_address_gets_its_city_and_one_outside_yokohama_is_refused():
    assert full_address("〒245-0061 戸塚区汲沢2-23-1") == "横浜市戸塚区汲沢2-23-1"
    assert full_address("川崎市中原区小杉町1-1") is None


@pytest.mark.parametrize(
    ("raw", "address"),
    [
        ("中屋敷地区センター\n　〒246-0004　瀬谷区中屋敷2-18-6", "横浜市瀬谷区中屋敷2-18-6"),
        ("〒247009 栄区鍛冶ヶ谷1-20", "横浜市栄区鍛冶ヶ谷1-20"),
        ("〒231-0801? 中区新山下3-15-4", "横浜市中区新山下3-15-4"),
    ],
)
def test_an_address_is_found_under_the_name_and_after_a_broken_post_code(raw, address):
    assert full_address(raw) == address


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("月曜日～土曜日 9時～21時、日曜日・祝日 9時～18時", "月〜土 9:00〜21:00、日・祝日 9:00〜18:00"),
        ("9:00 〜21:00(日曜、祝日〜17:00 まで)", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("平日 9:00～21:00(日・祝日 ～17:00)", "平日 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("平日 9:00～21:00、日曜・祝祭日 9:00～17:00", "平日 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("平日・土曜日9:00～21:00 日曜日・祝日 9:00～17:00", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("月～土...9:00～21:00。日・祝日...9:00～17:00", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("平日 月～土:9:00～21:00\n日・祝日:9:00～17:00", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("9:00～21:00（日、祭日 17:00）", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("9:00～21:00（月～土）\n9:00～18:00（日・祝日）", "月〜土 9:00〜21:00、日・祝日 9:00〜18:00"),
        ("開館時間 9:00～21:00。但し、日・祝日は 17:00閉館", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        ("月～土:9:00～21:00★日祝日:9:00～17:00", "月〜土 9:00〜21:00、日・祝日 9:00〜17:00"),
        (
            "9:00～21:00\n日祝日 9:00～17:00（体育室のご利用は16:30）",
            "月〜土 9:00〜21:00、日・祝日 9:00〜17:00（体育室のご利用は16:30）",
        ),
        ("午前9時～午後5時", "9:00〜17:00"),
        ("月曜から土曜日は午前9時から6時", "月〜土 9:00〜18:00"),
        ("お問い合わせください", None),
    ],
)
def test_opening_hours_take_one_short_form(raw, text):
    assert opening_hours(raw) == text


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        (
            "毎月第3月曜日 ※この日が祝日の時、その翌日。年末年始休館日 12月28日～1月4日",
            "第3月曜日（祝日の場合は翌日）、年末年始（12月28日〜1月4日）",
        ),
        (
            "第三月曜日(その日が祝日に当たるときはその翌日)。ただし、図書館の都合により変更するときがあります。；"
            "年末年始(12月28日～1月4日)",
            "第3月曜日（祝日の場合は翌日）、年末年始（12月28日〜1月4日）。変わることもある",
        ),
        ("年末年始(12月29日から1月3日)", "年末年始（12月29日〜1月3日）"),
        (
            "第2月曜日（第2月曜日が祝祭日にあたる場合は翌日に振替）　年末年始（12月28日～1月4日）",
            "第2月曜日（祝日の場合は翌日）、年末年始（12月28日〜1月4日）",
        ),
        (
            "・定期休館日　第1月曜日。祝日の場合は、次の平日。・年末年始は12月28日～翌年1月4日",
            "第1月曜日（祝日の場合は翌平日）、年末年始（12月28日〜1月4日）",
        ),
        ("第3月曜日（祝日の場合はその直後の休日でない日）", "第3月曜日（祝日の場合は翌平日）"),
        ("第2月曜日（（祝日の場合は翌日））が休館日です", "第2月曜日（祝日の場合は翌日）"),
        ("火曜日・金曜日・年末年始（12月29日～1月3日）", "火曜日、金曜日、年末年始（12月29日〜1月3日）"),
        ("", None),
    ],
)
def test_closed_days_take_one_short_form(raw, text):
    assert closed_days(raw) == text


def test_an_outline_without_hours_gives_none_and_keeps_nothing_of_the_text():
    assert outline("料理室と体育室があります。どなたでも使えます。") == (None, None)
    assert outline("2階は見本荘です。開館時間は9時から17時まで。休館日は第三月曜日。無料です。") == (
        "9:00〜17:00",
        "第3月曜日",
    )


@pytest.mark.parametrize(
    ("today", "text"),
    [
        (date(2026, 12, 30), "第3月曜日"),
        (date(2020, 3, 10), "大規模修繕による長期休館。2020年3月下旬まで休館中です。第3月曜日"),
    ],
)
def test_a_long_closure_is_told_only_until_the_month_it_ends(today, text):
    raw = "大規模修繕による長期休館。2020年3月下旬まで休館中です。休館日。第3月曜日"
    assert closed_days(raw, today) == text
