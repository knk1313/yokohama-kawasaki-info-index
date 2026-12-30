import json
from collections.abc import Mapping
from datetime import date, time

import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.yokohama_events import (
    DAYS_AHEAD,
    FAILURES_BEFORE_STOPPING,
    SITE,
    YOKOHAMA_EVENTS,
    YokohamaEventsAdapter,
    list_url,
    read_list,
    walk_list,
)
from info_pipeline.http import FetchResult
from info_pipeline.records import EventRecord

TODAY = date(2026, 12, 30)
CONTEXT = ExtractContext(today=TODAY)
CENTRE = '<a href="institution_detail.html?id=9001">みほん地区センター</a>'
WARD = '(<a href="/common/event2/totsuka/index.html" title="戸塚区版トップページ">戸塚区</a>)'


class Pages:
    def __init__(self, pages: Mapping[str, str | Exception]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def get(self, url: str) -> FetchResult:
        self.asked.append(url)
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return FetchResult(url, 200, "text/html; charset=utf-8", page.encode())


def item(
    event_id: str,
    name: str,
    when: str = "開催期間: 2027年1月9日(土) から 2027年1月16日(土) まで",
    where: str = f"{CENTRE} {WARD}",
) -> str:
    return f"""
    <li><input type="checkbox"><img src="free.gif" alt="当日参加自由">
      <h3><a href="event_detail.html?id={event_id}">{name}</a></h3>
      <p>あらましの文。開催日: 5月5日。場所: どこか</p>
      <p>{when}   [ 参加募集期間: 2026年12月1日(火) から 2027年1月5日(火) まで ]</p>
      <p>場所: {where}</p></li>"""


def listing(*items: str, total: int | None = None, start: int = 1) -> str:
    until = start + len(items) - 1
    count = len(items) if total is None else total
    return f"""<html><body><p>{count}件ヒットしました（{start}番～{until}番を表示）</p>
    <ul>{"".join(items)}</ul><a href="/common/event2/index.html">トップ</a></body></html>"""


def detail(**rows: str) -> str:
    named = {"日程": "2027年1月9日(土) 10時00分 から 11時00分 まで", **rows}
    cells = "".join(f"<tr><th>{label}</th><td>{value}</td></tr>" for label, value in named.items() if value)
    return f"""<h2>題名</h2><table><tr><th>あらまし</th><td>みほんの説明文です。</td></tr>{cells}
    <tr><th>問合せ・申込み先</th><td>担当 見本 花子<br>TEL 000-0000-0000</td></tr></table>"""


def url(event_id: str) -> str:
    return f"{SITE}event_detail.html?id={event_id}"


FIRST_PAGE = list_url(TODAY, date(2027, 3, 30), 0)


def fetch(pages: Mapping[str, str | Exception]):
    fetcher = Pages(pages)
    return YokohamaEventsAdapter(YOKOHAMA_EVENTS.spec, today=lambda: TODAY).fetch(fetcher), fetcher


def one_event(name: str = "ヨガ教室", entry: Mapping[str, str] | None = None, **rows: str) -> EventRecord:
    listed = {"when": "", **(entry or {})}
    documents, _ = fetch({FIRST_PAGE: listing(item("101", name, **listed)), url("101"): detail(**rows)})
    assert documents.failures == []
    (record,) = YOKOHAMA_EVENTS.extract(documents[0], CONTEXT)
    assert isinstance(record, EventRecord)
    return record


def test_asks_for_the_next_ninety_days_from_today():
    assert DAYS_AHEAD == 90
    assert "term_after=2026-12-30&term_before=2027-03-30" in FIRST_PAGE


def test_reads_name_venue_ward_and_period_of_a_listed_event_and_not_its_description():
    (entry,) = read_list(listing(item("101", "ヨガ教室")).encode()).entries
    assert (entry.id, entry.name, entry.institution, entry.venue, entry.ward) == (
        "101",
        "ヨガ教室",
        "9001",
        "みほん地区センター",
        "戸塚区",
    )
    assert entry.span == (date(2027, 1, 9), date(2027, 1, 16))


def test_reads_a_venue_that_has_no_page_of_its_own():
    (entry,) = read_list(listing(item("101", "サロン", where=f"みほん支店 2階ホール {WARD}")).encode()).entries
    assert (entry.institution, entry.venue, entry.ward) == (None, "みほん支店 2階ホール", "戸塚区")


@pytest.mark.parametrize("page", ["<html><body>メンテナンス中です</body></html>", listing(total=555)])
def test_a_list_that_no_longer_looks_like_the_list_is_an_error(page):
    with pytest.raises(ValueError):
        read_list(page.encode())


def test_walks_every_page_and_stops_at_the_count_the_site_gives():
    pages = {
        list_url(TODAY, None, 0): listing(item("1", "甲"), item("2", "乙"), total=3),
        list_url(TODAY, None, 2): listing(item("2", "乙"), item("3", "丙"), total=3, start=2),
    }
    fetcher = Pages(pages)
    entries, failures = walk_list(fetcher, TODAY, None)
    assert ([entry.id for entry in entries], failures, len(fetcher.asked)) == (["1", "2", "3"], [], 2)


def test_a_list_page_that_failed_is_reported_and_the_pages_after_it_are_still_read():
    pages = {
        list_url(TODAY, None, 0): listing(*(item(str(n), "甲") for n in range(20)), total=41),
        list_url(TODAY, None, 20): RuntimeError("503"),
        list_url(TODAY, None, 40): listing(item("99", "乙"), total=41, start=41),
    }
    entries, failures = walk_list(Pages(pages), TODAY, None)
    assert len(entries) == 21
    assert [failure.url for failure in failures] == [list_url(TODAY, None, 20)]


def test_a_list_that_never_ends_stops_at_the_page_limit_and_says_so():
    class Endless(Pages):
        def get(self, url: str) -> FetchResult:
            self.asked.append(url)
            return FetchResult(url, 200, None, listing(item("1", "甲"), total=9999).encode())

    fetcher = Endless({})
    _, failures = walk_list(fetcher, TODAY, None, max_pages=4)
    assert (len(fetcher.asked), len(failures)) == (4, 1)


def test_the_first_list_page_failing_fails_the_whole_run():
    with pytest.raises(RuntimeError):
        fetch({FIRST_PAGE: RuntimeError("503")})


def test_each_event_is_a_document_and_a_failed_page_leaves_the_others_and_is_reported():
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(item("101", "ヨガ教室"), item("102", "書道教室")),
            url("101"): RuntimeError("timeout"),
            url("102"): detail(日程="2027年1月9日(土)<br>2027年1月16日(土)"),
        }
    )
    assert [document.url for document in documents] == [url("102")]
    assert [failure.url for failure in documents.failures] == [url("101")]


def test_a_page_without_a_readable_schedule_is_a_failure_and_not_an_event_without_days():
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(item("101", "ヨガ教室"), item("102", "書道教室")),
            url("101"): "<h2>ヨガ教室</h2><p>作り直し中</p>",
            url("102"): detail(日程="近日公開"),
        }
    )
    assert list(documents) == []
    assert len(documents.failures) == 2


def test_stops_asking_after_several_failures_in_a_row():
    ids = [str(n) for n in range(100, 120)]
    documents, fetcher = fetch(
        {FIRST_PAGE: listing(*(item(n, f"教室{n}") for n in ids)), **{url(n): RuntimeError("503") for n in ids}}
    )
    assert len(fetcher.asked) == 1 + FAILURES_BEFORE_STOPPING
    assert len(documents.failures) == FAILURES_BEFORE_STOPPING + 1


def test_the_stored_body_holds_no_description_person_or_phone_and_is_the_same_for_the_same_page():
    pages = {
        FIRST_PAGE: listing(item("101", "ヨガ教室", when="")),
        url("101"): detail(日程詳細="持ち物は担当の見本まで。お電話ください"),
    }
    first, second = fetch(pages)[0][0], fetch(pages)[0][0]
    assert first.body == second.body
    text = first.body.decode()
    assert not any(word in text for word in ("説明文", "見本", "000-0000", "あらまし", "電話"))
    assert json.loads(text)["held"] == [["2027-01-09", "2027-01-09", "10:00", "11:00", True]]


def test_an_event_becomes_a_record_with_only_facts_and_links():
    record = one_event(対象者層="一般   シニア", 費用負担="1,200円(材料費込)", 募集定員="先着20人")
    assert (record.external_key, record.source_url, record.official_url) == ("101", url("101"), url("101"))
    assert (record.city_slug, record.venue_name, record.category_slug) == (
        "yokohama-totsuka",
        "みほん地区センター",
        "sports",
    )
    assert (record.is_free, record.fee_text, record.audiences) == (False, "1,200円（材料費込）", ["一般", "シニア"])
    assert (record.summary, record.address, record.organizer_name) == (None, None, None)
    (session,) = record.occurrences
    assert (session.starts_on, session.start_time, session.end_time, session.days_known) == (
        date(2027, 1, 9),
        time(10),
        time(11),
        True,
    )


def test_sessions_already_over_are_left_out():
    record = one_event(日程="2026年12月1日(火)<br>2026年12月30日(水)<br>2027年1月5日(火)")
    assert [o.starts_on for o in record.occurrences] == [date(2026, 12, 30), date(2027, 1, 5)]


def test_an_event_whose_sessions_are_all_over_yields_nothing():
    documents, _ = fetch(
        {FIRST_PAGE: listing(item("101", "ヨガ教室", when="")), url("101"): detail(日程="2026年12月1日(火)")}
    )
    assert list(YOKOHAMA_EVENTS.extract(documents[0], CONTEXT)) == []


def test_an_exhibition_given_only_as_a_period_says_that_its_days_are_not_known():
    record = one_event(
        "ぬりえ展", 日程="2027年1月5日(火) から 2027年1月31日(日) まで", 開催時刻="09時00分 から 17時00分 まで"
    )
    (period,) = record.occurrences
    assert (period.starts_on, period.ends_on, period.start_time, period.days_known) == (
        date(2027, 1, 5),
        date(2027, 1, 31),
        None,
        False,
    )


def test_hours_that_are_written_but_not_understood_are_flagged_so_saved_hours_are_kept():
    assert "hours_unread" in one_event(日程="2027年1月16日(土)", 日程詳細="18:10～17:40").flags
    assert "hours_unread" not in one_event(日程="2027年1月16日(土)").flags


@pytest.mark.parametrize(
    ("condition", "layers", "expected"),
    [
        ("小学3年生～中学3年生", "こども・青少年", ["小学3年生〜中学3年生"]),
        ("16歳以上", "一般 シニア", ["16歳以上"]),
        ("キャンセルの場合、原則として返金には応じかねます", "一般 シニア", ["一般", "シニア"]),
        ("小学生以下は保護者同伴", "一般 シニア", ["一般", "シニア"]),
        ("", "乳幼児 こども・青少年 一般 シニア", ["どなたでも"]),
        ("なし", "", []),
    ],
)
def test_a_stated_condition_on_who_may_come_is_preferred_to_the_broad_layers(condition, layers, expected):
    assert one_event(参加条件=condition, 対象者層=layers).audiences == expected


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("見本)ひよこ会", "ひよこ会"),
        ("キッズダンス2701", "キッズダンス"),
        ("ドラム教室2701木曜クラス", "ドラム教室 木曜クラス"),
        ("お話会(1月)", "お話会（1月）"),
        ("2027年の星空", "2027年の星空"),
    ],
)
def test_office_marks_are_taken_off_the_name(raw, shown):
    assert one_event(raw).name == shown


@pytest.mark.parametrize(
    "name", ["見本)休館日", "トレーニング室利用者募集!!", "冬の定期教室 参加者募集", "学習室 休室のお知らせ"]
)
def test_closures_and_calls_for_users_are_not_asked_for(name):
    documents, fetcher = fetch({FIRST_PAGE: listing(item("101", name))})
    assert (list(documents), documents.failures, len(fetcher.asked)) == ([], [], 1)


def test_a_call_for_donated_goods_in_the_subtitle_is_not_an_event():
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(item("101", "チャリティーバザー", when="")),
            url("101"): detail(サブタイトル="まつりで販売する献品の募集"),
        }
    )
    assert (list(documents), documents.failures) == ([], [])


def test_the_same_event_registered_twice_is_kept_once():
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(item("101", "ヨガ教室", when=""), item("102", "ヨガ教室", when="")),
            url("101"): detail(),
            url("102"): detail(),
        }
    )
    assert [document.url for document in documents] == [url("101")]


def two_pages(first: str, second: str, names: tuple[str, str] = ("ヨガ教室", "ヨガ教室")):
    entries = item("102", names[1], when=""), item("101", names[0], when="")
    documents, _ = fetch({FIRST_PAGE: listing(*entries), url("101"): first, url("102"): second})
    assert documents.failures == []
    return [record for document in documents for record in YOKOHAMA_EVENTS.extract(document, CONTEXT)]


def test_two_registrations_that_agree_but_say_different_amounts_become_one_with_the_lowest_number_and_all_facts():
    bare, full = detail(日程="2027年1月9日(土)"), detail(費用負担="500円", 対象者層="一般")
    for first, second in ((bare, full), (full, bare)):
        (record,) = two_pages(first, second, ("ヨガ教室", "舞岡)ヨガ　教室"))
        assert (record.external_key, record.name) == ("101", "ヨガ教室")
        assert (record.fee_text, record.audiences, record.occurrences[0].start_time) == ("500円", ["一般"], time(10))


@pytest.mark.parametrize(
    "other",
    [
        {"日程": "2027年1月9日(土) 13時00分 から 14時00分 まで"},
        {"日程": "2027年1月16日(土) 10時00分 から 11時00分 まで"},
        {"費用負担": "800円"},
        {"対象者層": "シニア"},
        {"日程": "2027年1月9日(土)", "日程詳細": "18:10～17:40", "費用負担": "500円"},
    ],
)
def test_two_registrations_that_disagree_on_a_fact_stay_two_events(other):
    records = two_pages(detail(費用負担="500円", 対象者層="一般"), detail(**other))
    assert sorted(record.external_key for record in records) == ["101", "102"]


def test_a_bare_registration_beside_two_that_differ_is_given_the_facts_of_neither():
    entries = [item(number, "ヨガ教室", when="") for number in ("101", "102", "103")]
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(*entries),
            url("101"): detail(日程="2027年1月9日(土)"),
            url("102"): detail(日程="2027年1月9日(土) 10時00分 から 11時00分 まで"),
            url("103"): detail(日程="2027年1月9日(土) 13時00分 から 14時00分 まで"),
        }
    )
    records = [record for document in documents for record in YOKOHAMA_EVENTS.extract(document, CONTEXT)]
    assert [record.occurrences[0].start_time for record in records] == [None, time(10), time(13)]


def test_an_event_whose_double_could_not_be_read_is_reported_and_left_as_it_was_saved():
    for broken, read in (("101", "102"), ("102", "101")):
        documents, _ = fetch(
            {
                FIRST_PAGE: listing(item("101", "ヨガ教室", when=""), item("102", "ヨガ教室", when="")),
                url(broken): RuntimeError("503"),
                url(read): detail(),
            }
        )
        assert list(documents) == []
        assert {(failure.url, failure.one_page) for failure in documents.failures} == {
            (url("101"), True),
            (url("102"), True),
        }


def test_an_event_of_the_same_name_on_another_day_does_not_wait_for_the_page_that_failed():
    later = "開催日: 2027年2月6日(土)"
    documents, _ = fetch(
        {
            FIRST_PAGE: listing(item("101", "親子ひろば"), item("102", "親子ひろば", when=later)),
            url("101"): RuntimeError("503"),
            url("102"): detail(日程="2027年2月6日(土)"),
        }
    )
    assert [document.url for document in documents] == [url("102")]


def test_only_a_single_page_that_failed_is_marked_as_one_page_and_a_gap_in_the_reading_is_not():
    ids = [str(n) for n in range(100, 120)]
    documents, _ = fetch(
        {FIRST_PAGE: listing(*(item(n, f"教室{n}") for n in ids)), **{url(n): RuntimeError("503") for n in ids}}
    )
    assert [failure.one_page for failure in documents.failures] == [True] * FAILURES_BEFORE_STOPPING + [False]
    pages = {
        list_url(TODAY, None, 0): listing(*(item(str(n), "甲") for n in range(20)), total=21),
        list_url(TODAY, None, 20): RuntimeError("503"),
    }
    _, failures = walk_list(Pages(pages), TODAY, None)
    assert [failure.one_page for failure in failures] == [False]


def test_an_event_outside_the_city_is_left_out_and_one_for_the_whole_city_keeps_the_city():
    away = item("101", "スキー教室", when="", where="みほん高原 (市外)")
    whole = item("102", "スタンプラリー", when="", where="市内各所 (全市（※複数区で開催）)")
    documents, _ = fetch({FIRST_PAGE: listing(away, whole), url("102"): detail()})
    (record,) = YOKOHAMA_EVENTS.extract(documents[0], CONTEXT)
    assert (len(documents), record.city_slug, record.venue_name) == (1, "yokohama", "市内各所")


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        ("【中止】ヨガ教室", "cancelled"),
        ("ヨガ教室（中止）", "cancelled"),
        ("舞岡)【延期】ヨガ教室", "postponed"),
        ("【中止】舞岡)ヨガ教室", "cancelled"),
        ("ヨガ教室", "unknown"),
    ],
)
def test_a_cancelled_event_keeps_that_status_and_loses_the_mark_in_its_name(raw, status):
    record = one_event(raw)
    assert (record.name, record.event_status) == ("ヨガ教室", status)


def test_a_cancelled_registration_and_a_running_one_stay_two_events():
    assert len(two_pages(detail(), detail(), ("【中止】ヨガ教室", "ヨガ教室"))) == 2


@pytest.mark.parametrize(
    ("cell", "free", "text"),
    [
        ("無料", True, None),
        ("無料<br>ただし材料費500円", None, "無料。ただし材料費500円"),
        ("500円<br>(材料費込)", False, "500円"),
        ("なし", None, None),
        ("500円 電話000-0000-0000", False, None),
    ],
)
def test_the_whole_fee_cell_is_read_and_only_a_short_text_without_contacts_is_kept(cell, free, text):
    record = one_event(費用負担=cell)
    assert (record.is_free, record.fee_text) == (free, text)


def test_names_venues_and_audiences_take_one_width_of_letters():
    where = f'<a href="institution_detail.html?id=9001">みほんｾﾝﾀｰ(３階)</a> {WARD}'
    record = one_event("ＹＯＧＡ教室（初級）!", {"where": where}, 参加条件="１６歳以上")
    assert (record.name, record.venue_name, record.audiences) == (
        "YOGA教室（初級）！",
        "みほんセンター（3階）",
        ["16歳以上"],
    )


def test_the_application_form_is_kept_as_a_link():
    record = one_event(HPの申込みフォーム='<a href="https://example.com/form">https://example.com/form</a>')
    assert record.application_url == "https://example.com/form"


def test_reads_a_page_that_uses_a_definition_list_or_plain_cells():
    for page in (
        "<dl><dt>日程</dt><dd>2027年1月9日(土)</dd><dd>2027年1月16日(土)</dd></dl>",
        "<table><tr><td>日程</td><td>2027年1月9日(土)</td></tr><tr><td></td><td>2027年1月16日(土)</td></tr></table>",
    ):
        documents, _ = fetch({FIRST_PAGE: listing(item("101", "ヨガ教室")), url("101"): page})
        (record,) = YOKOHAMA_EVENTS.extract(documents[0], CONTEXT)
        assert [o.starts_on.day for o in record.occurrences] == [9, 16]
