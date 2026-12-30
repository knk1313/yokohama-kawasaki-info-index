from datetime import date
from unittest.mock import create_autospec

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.kawasaki_children import INDEX, KAWASAKI_CHILDREN, center_facts
from info_pipeline.http import FetchResult, PoliteFetcher

SITE = "https://www.city.kawasaki.jp"
WARDS = {"川崎区": 4, "幸区": 5, "中原区": 1, "高津区": 6, "宮前区": 3, "多摩区": 2, "麻生区": 7}
INDEX_HTML = "".join(
    f'<li><a href="/kodomo/category/272-12-{number}-0-0-0-0-0-0-0.html">{ward}のこども文化センター一覧</a></li>'
    for ward, number in WARDS.items()
)


def ward_url(ward: str) -> str:
    return f"{SITE}/kodomo/category/272-12-{WARDS[ward]}-0-0-0-0-0-0-0.html"


def center_url(number: int) -> str:
    return f"{SITE}/450/page/{number:010d}.html"


def center(address: str = "多摩区菅北浦3‐11‐1", more: str = "") -> str:
    return f"""
      <h1>菅こども文化センター</h1>
      <h2>施設概要</h2>
      <h3>所在地</h3><div><p>〒214-0000　{address}</p></div>
      <h3>最寄り駅</h3><p>駅から徒歩5分</p>
      <h3>連絡先</h3><p>電話：000-000-0000</p>
      <h2>運営内容</h2>
      <h3>開館日・時間</h3><p>月～土　9：30～21：00<br>日・祝日　9：30～18：00</p>
      {more}
      <h3>利用料</h3><p>無料</p>
      <h2>お問い合わせ先</h2><p>住所: 〒210-0000　川崎市川崎区宮本町1番地</p>
    """


def site() -> dict[str, str]:
    pages = {INDEX: INDEX_HTML}
    for number, ward in enumerate(WARDS, 1):
        pages[ward_url(ward)] = f'<li><a href="/450/page/{number:010d}.html">{ward}第一こども文化センター</a></li>'
        pages[center_url(number)] = center(f"{ward}一丁目{number}‐1")
    return pages


def fetch(pages: dict[str, str]):
    def get(url: str) -> FetchResult:
        if url not in pages:
            raise ConnectionError(url)
        return FetchResult(url, 200, "text/html", pages[url].encode())

    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.side_effect = get
    return KAWASAKI_CHILDREN.fetch(fetcher)


def test_makes_a_facility_from_each_page_that_the_ward_lists_link_to():
    documents = fetch(site())
    assert (len(documents), documents.failures) == (7, [])
    [record] = KAWASAKI_CHILDREN.extract(documents[0], ExtractContext(today=date(2026, 12, 30)))
    assert (record.kind, record.category_slug, record.city_slug) == ("facility", "childcare", "kawasaki-kawasaki")
    assert record.external_key == "/450/page/0000000001.html"
    assert record.name == "川崎区第一こども文化センター"
    assert record.address == "川崎市川崎区一丁目1-1"
    assert record.is_free is True
    assert record.source_url == record.official_url == center_url(1)


def test_says_that_the_new_year_closing_has_to_be_checked_since_the_pages_name_no_closing_day():
    facts = center_facts(center(), "菅こども文化センター")
    assert facts["hours"] == "月〜土 9:30〜21:00、日・祝日 9:30〜18:00（年末年始は公式サイトで確認）"
    assert facts["closed"] is None


def test_uses_the_closing_days_once_a_page_names_them():
    facts = center_facts(center(more="<h3>休館日</h3><p>年末年始（12/29～1/3）</p>"), "菅こども文化センター")
    assert facts["hours"] == "月〜土 9:30〜21:00、日・祝日 9:30〜18:00"
    assert facts["closed"] == "年末年始（12/29〜1/3）"


def test_no_phone_number_enters_the_stored_body():
    assert all(b"000-000-0000" not in document.body for document in fetch(site()))


def test_leaves_out_the_date_after_a_name_and_a_private_center_in_the_same_list():
    pages = site()
    pages[ward_url("多摩区")] = """
      <a href="/450/page/0000000006.html">錦ヶ丘こども文化センター[2025年7月16日]</a>
      <a href="/450/page/0000031289.html">すかいきっず（民間児童館）[2023年8月8日]</a>
    """
    names = [document.body.decode() for document in fetch(pages)]
    assert len(names) == 7 and any('"name": "錦ヶ丘こども文化センター"' in name for name in names)


def test_a_page_that_fails_or_cannot_be_read_is_reported_and_the_others_go_on():
    pages = site()
    del pages[center_url(1)]
    pages[center_url(2)] = "<h1>移転しました</h1>"
    del pages[ward_url("麻生区")]
    documents = fetch(pages)
    assert len(documents) == 4
    assert [failure.url for failure in documents.failures] == [ward_url("麻生区"), center_url(1), center_url(2)]


def test_a_center_that_fails_is_only_its_own_failure_when_every_list_was_read():
    pages = site()
    del pages[center_url(1)]
    [failure] = fetch(pages).failures
    assert failure.one_page
    del pages[ward_url("麻生区")]
    assert [failure.one_page for failure in fetch(pages).failures] == [False, False]


def test_a_list_without_the_seven_wards_is_an_error():
    with pytest.raises(LookupError):
        fetch({INDEX: "<p>新しいサイト</p>"})
