import json
from dataclasses import replace
from datetime import date, time, timedelta
from unittest.mock import create_autospec
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from info_pipeline.adapters.base import ExtractContext
from info_pipeline.adapters.kawasaki_events import ABOUT, API, KAWASAKI_EVENTS, event_facts, reduced, sessions
from info_pipeline.http import FetchResult, PoliteFetcher

TODAY = date(2026, 12, 30)
ADAPTER = replace(KAWASAKI_EVENTS, today=lambda: TODAY)


def day(on: str, start: str = "10:00:00", end: str = "12:00:00", note: str = "") -> dict[str, str]:
    return {"date": on, "time_from": start, "time_to": end, "time_ext": note, "date_w": "土曜日"}


def daily(first: str, last: str, **times: str) -> list[dict[str, str]]:
    begin, end = date.fromisoformat(first), date.fromisoformat(last)
    return [day(str(begin + timedelta(days=n)), **times) for n in range((end - begin).days + 1)]


def event(**changes: object) -> dict[str, object]:
    return {
        "title": "高津市民館「ぽかぽかおはなし会」",
        "content": "説明文です",
        "status": "公開中",
        "status_ext": "",
        "date_list": [day("2027-01-09"), day("2027-01-23")],
        "type1": "子ども・子育て,遊び",
        "type2": "行政",
        "target": "幼児,乳児",
        "place": "高津区",
        "event_location": [],
        "place_adr": "神奈川県川崎市高津区溝口１丁目４−１ ノクティプラザ2　11階　高津市民館",
        "place_lat": 35.5990023,
        "place_lon": 139.6128841,
        "cost_ext": "",
        "entry_list": [{"entry_tel": "000-000-0000", "entry_mail": "someone@example.jp", "entry_url": ""}],
        "rel_list": [{"rel_alt": "公式", "rel_url": "https://www.example.jp/event/1800/"}],
        "organizer": "主催者の名前",
        "contact_list": [{"contact": "担当者", "contact_tel": "000-000-0000"}],
        "open_url": None,
        "upd_date": "2026-04-09 18:50:50",
        "created_date": "2026-04-09 18:49:23",
    } | changes


def facts(**changes: object) -> dict[str, object]:
    found = event_facts(event(**changes))
    assert found is not None
    return found


def spans(rows: list[dict[str, str]], name: str = "展覧会") -> list[tuple[str, str, bool]]:
    return [
        (session.starts_on.strftime("%m-%d"), session.ends_on.strftime("%m-%d"), session.days_known)
        for session in sessions(rows, name)
    ]


def serve(*pages: list[dict[str, object]] | None, total: int | None = None) -> PoliteFetcher:
    count = sum(len(page or []) for page in pages) if total is None else total

    def get(url: str) -> FetchResult:
        number = int(parse_qs(urlsplit(url).query)["page"][0])
        page = pages[number - 1]
        if page is None:
            raise httpx.ReadTimeout("slow")
        body = {"page": number, "total_pages": len(pages), "total_numbers": count, "event_data": page}
        return FetchResult(url, 200, "application/json", json.dumps(body).encode())

    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.side_effect = get
    return fetcher


def record(**changes: object):
    [document] = ADAPTER.fetch(serve([event(**changes)]))
    [found] = ADAPTER.extract(document, ExtractContext(today=TODAY))
    return found


def test_makes_an_event_from_what_the_city_app_answers():
    found = record()
    assert found.name == "高津市民館「ぽかぽかおはなし会」"
    assert (found.city_slug, found.category_slug, found.event_status) == ("kawasaki-takatsu", "kids", "scheduled")
    assert (found.address, found.venue_name) == ("川崎市高津区溝口1丁目4-1", "高津市民館")
    assert (found.latitude, found.longitude) == (35.599002, 139.612884)
    assert [(o.starts_on, o.start_time, o.end_time) for o in found.occurrences] == [
        (date(2027, 1, 9), time(10), time(12)),
        (date(2027, 1, 23), time(10), time(12)),
    ]
    assert found.audiences == ["幼児", "乳児"]
    assert (found.is_free, found.fee_text) == (None, None)
    assert found.official_url == "https://www.example.jp/event/1800/"


def test_asks_for_one_year_with_both_ends_and_reads_every_page_into_one_document_with_one_address():
    others = [event(title=f"第{n}回コンサート", created_date=f"2026-12-0{n} 10:00:00") for n in (1, 2)]
    fetcher = serve([event()], others)
    documents = ADAPTER.fetch(fetcher)
    assert [call.args[0] for call in fetcher.get.call_args_list] == [
        f"{API}?from=2026-12-30&to=2027-12-30&page=1",
        f"{API}?from=2026-12-30&to=2027-12-30&page=2",
    ]
    assert [document.url for document in documents] == [API]
    assert len(json.loads(documents[0].body)) == 3
    assert documents.failures == []


def test_the_body_does_not_change_with_the_day_it_is_read_or_the_order_of_the_answer():
    pair = [event(), event(title="第1回コンサート", created_date="2026-12-01 10:00:00")]
    [first] = ADAPTER.fetch(serve(pair))
    [second] = replace(ADAPTER, today=lambda: TODAY + timedelta(days=1)).fetch(serve(pair[::-1]))
    assert first.body == second.body


def test_descriptions_organizers_contacts_and_time_notes_do_not_enter_the_body():
    [document] = ADAPTER.fetch(serve([event(date_list=[day("2027-01-09", note="問い合わせは佐藤まで")])]))
    body = document.body.decode()
    for private in ("説明文", "主催者の名前", "担当者", "000-000-0000", "someone@example.jp", "佐藤"):
        assert private not in body


def test_a_phone_number_or_an_address_for_mail_written_as_the_venue_or_the_fee_is_dropped():
    found = facts(place_adr="川崎市高津区溝口1-4-1 会館（044-000-0000）", cost_ext="500円 a@example.jp")
    assert (found["venue"], found["fee"], found["free"]) == (None, None, False)


def test_a_later_page_that_fails_is_reported_and_the_rest_is_used():
    documents = ADAPTER.fetch(serve([event()], None, total=150))
    assert len(json.loads(documents[0].body)) == 1
    assert len(documents.failures) == 1


def test_fewer_events_than_announced_are_reported_so_that_the_missing_ones_do_not_become_stale():
    documents = ADAPTER.fetch(serve([event()], total=3))
    assert len(documents) == 1 and "3件のうち1件" in documents.failures[0].message


def test_an_event_that_cannot_be_read_is_reported_and_the_others_are_used():
    documents = ADAPTER.fetch(serve([event(), event(date_list=[day("未定")])]))
    assert len(json.loads(documents[0].body)) == 1
    assert "1件" in documents.failures[0].message


@pytest.mark.parametrize(
    "answer",
    [
        {"status": 500, "message": "error"},
        {"page": 1, "total_pages": 0, "total_numbers": 0, "event_data": []},
        {"page": 1, "total_pages": 999, "total_numbers": 1, "event_data": [event()]},
        {"page": 2, "total_pages": 2, "total_numbers": 1, "event_data": [event()]},
        {"page": 1, "total_pages": 1, "total_numbers": 1, "event_data": [{"title": "催し"}]},
    ],
)
def test_an_answer_of_another_shape_is_an_error_and_never_reads_as_no_events(answer):
    fetcher = create_autospec(PoliteFetcher, instance=True)
    fetcher.get.return_value = FetchResult(API, 200, "application/json", json.dumps(answer).encode())
    with pytest.raises((ValueError, LookupError)):
        ADAPTER.fetch(fetcher)


def test_only_days_from_today_on_become_occurrences_and_an_event_without_any_is_left_out():
    past = event(title="終わったコンサート", date_list=[day("2026-12-29")], created_date="2026-12-01 00:00:00")
    [document] = ADAPTER.fetch(serve([event(date_list=[day("2026-12-29"), day("2026-12-30")]), past]))
    [found] = ADAPTER.extract(document, ExtractContext(today=TODAY))
    assert [o.starts_on for o in found.occurrences] == [TODAY]


def test_the_key_is_the_time_of_registration_and_the_title_without_notes_in_brackets_that_change_later():
    before = facts(title="親子で農業！地域の食と農")
    after = facts(title="【残席わずか】親子で農業！ 地域の食と農")
    assert before["key"] == after["key"] == "2026-04-09 18:49:23 親子で農業!地域の食と農"


def test_events_registered_in_the_same_second_keep_keys_of_their_own():
    pair = [event(title="【午前】ヨガ"), event(title="【午後】ヨガ", date_list=[day("2027-01-09", "14:00", "15:00")])]
    events, _ = reduced(pair)
    assert len({found["key"] for found in events}) == 2


def test_the_key_of_one_does_not_depend_on_whether_another_of_the_same_second_is_in_the_answer():
    morning = event(title="【午前】ヨガ")
    afternoon = event(title="【午後】ヨガ", date_list=[day("2027-01-09", "14:00", "15:00")])
    [alone], _ = reduced([morning])
    assert alone["key"] in {found["key"] for found in reduced([morning, afternoon])[0]}


@pytest.mark.parametrize(
    "title",
    [
        "【満席】ヨガ教室",
        "【残席わずか！】ヨガ教室",
        "【受付中】ヨガ教室",
        "ヨガ教室 ※満席",
        "ヨガ教室　※定員に達しました",
        "ヨガ教室（キャンセル待ち）",
        "ヨガ教室 満席となりました！",
        "ヨガ教室　参加者募集中♪",
    ],
)
def test_a_note_on_the_state_of_entries_added_to_the_title_later_does_not_change_the_key(title):
    assert facts(title=title)["key"] == facts(title="ヨガ教室")["key"]


@pytest.mark.parametrize("title", ["ヨガ教室 午後の部", "【親子】ヨガ教室", "ヨガ教室（初級）"])
def test_a_word_in_the_title_that_tells_events_apart_stays_in_the_key(title):
    assert facts(title=title)["key"] != facts(title="ヨガ教室")["key"]


def test_the_same_title_registered_in_the_same_second_for_another_time_is_another_event_with_another_key():
    pair = [event(title="ヨガ"), event(title="ヨガ", date_list=[day("2027-03-09", "14:00", "15:00")])]
    events, _ = reduced(pair)
    assert len({found["key"] for found in events}) == 2


def test_two_labels_that_differ_are_two_events_even_when_their_days_and_hours_are_the_same():
    events, _ = reduced(
        [event(title="【A会場】ヨガ"), event(title="【B会場】ヨガ", created_date="2026-05-01 00:00:00")]
    )
    assert len(events) == 2


def test_an_event_registered_twice_is_listed_once_under_the_first_registration():
    again = event(title="【講座】高津市民館「ぽかぽかおはなし会」", created_date="2026-05-01 00:00:00")
    for rows in ([event(), again], [again, event()]):
        [found], _ = reduced(rows)
        assert found["key"].startswith("2026-04-09")


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "出演団体・実行委員大募集！"},
        {"title": "【受付終了しました】親子で農業"},
        {"title": "水泳教室 第3期募集の申込終了"},
        {"title": "児童手当の現況届"},
        {"title": "川崎駅発着｜那須ウィンターステイ"},
        {"title": "スキーキャンプ・かたしな高原"},
        {"title": "小学生スキー教室"},
        {"title": "オンライン講演会", "place_adr": ""},
        {"place": "東京都", "place_adr": "東京都中野区東中野4-4-1"},
        {"place": "その他", "place_adr": "栃木県那須郡那須町高久乙1"},
        {"place": "オンライン", "place_adr": ""},
        {"date_list": []},
    ],
)
def test_recruiting_notices_and_events_outside_the_two_cities_are_not_listed(changes):
    assert event_facts(event(**changes)) is None


@pytest.mark.parametrize(
    "title",
    [
        "ウイスキー講座",
        "スキー場の写真展",
        "軽井沢高原の植物展",
        "室内スキー体験",
        "応急手当講習会",
        "まちづくり協議会のもちつき大会",
    ],
)
def test_a_word_that_also_stands_in_notices_and_trips_does_not_drop_an_event_held_in_the_city(title):
    assert facts(title=title)["name"] == title


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("高津歴史ウォーキング参加者募集", "高津歴史ウォーキング"),
        ("研修「桜のアート作品を作ろう」参加者募集について", "研修「桜のアート作品を作ろう」"),
        ("「はじめてのリトミック」の参加者を募集します！", "「はじめてのリトミック」"),
        ("はじめてのリトミック 参加者募集中です。", "はじめてのリトミック"),
    ],
)
def test_an_event_that_looks_for_people_to_take_part_is_listed_under_its_name_alone(title, name):
    assert facts(title=title)["name"] == name


def test_a_council_named_as_the_host_does_not_make_an_event_a_notice():
    assert facts(title="在宅療養推進協議会主催 市民シンポジウム")["name"] == "在宅療養推進協議会主催 市民シンポジウム"


def test_the_ward_of_the_address_wins_over_the_ward_the_event_is_registered_under():
    assert facts(place="川崎区", place_adr="川崎市宮前区宮前平2-20-5 宮前区役所")["area"] == "kawasaki-miyamae"
    assert facts(place="横浜市", place_adr="横浜市鶴見区中央1-1 会館")["area"] == "yokohama-tsurumi"


@pytest.mark.parametrize(
    ("written", "address", "venue"),
    [
        ("幸区戸手本町1丁目11番地1 幸区役所（地図参照）", "川崎市幸区戸手本町1丁目11番地1", "幸区役所"),
        ("神奈川県川崎市高津区久本1-5-19 久本薬医門公園", "川崎市高津区久本1-5-19", "久本薬医門公園"),
        ("高津区平1--1-10 向丘出張所", "川崎市高津区平1-1-10", "向丘出張所"),
        ("神奈川県川崎市高津区諏訪３丁目１３−８", "川崎市高津区諏訪3丁目13-8", None),
        ("川崎市7丁目16-1 生田出張所 大会議室B", None, "生田出張所 大会議室B"),
        ("", None, None),
    ],
)
def test_the_place_is_split_into_the_address_and_the_venue(written, address, venue):
    found = facts(place_adr=written)
    assert (found["address"], found["venue"]) == (address, venue)


def test_a_childrens_center_named_at_the_start_of_the_title_is_the_venue_unless_a_note_names_another():
    title = "大師こども文化センター「ひよこサロン」"
    address = "神奈川県川崎市川崎区大師公園１−４"
    assert facts(title=title, place_adr=address)["venue"] == "大師こども文化センター"
    assert facts(title=title, place_adr="川崎市川崎区堤根1-1")["venue"] is None
    elsewhere = [day("2027-01-09", note="【会場】情報文化センター")]
    assert facts(title=title, place_adr=address, date_list=elsewhere)["venue"] is None


def test_a_second_venue_is_said_as_others_since_the_answer_does_not_say_which_day_is_where():
    other = [{"venue_address": "川崎市川崎区宮本町1", "place": "川崎区"}]
    found = facts(event_location=other)
    assert found["venue"] == "高津市民館ほか"
    assert (found["address"], found["latitude"], found["longitude"], found["area"]) == (None, None, None, "kawasaki")
    near = [{"venue_address": "川崎市高津区久本1-1", "place": "高津区"}]
    assert facts(event_location=near)["area"] == "kawasaki-takatsu"


def test_the_first_place_again_in_the_list_of_places_is_not_another_venue():
    same = [{"venue_address": event()["place_adr"], "place": "高津区"}]
    assert facts(event_location=same)["address"] == "川崎市高津区溝口1丁目4-1"


def test_no_venue_is_said_when_one_day_is_left_and_the_answer_names_several_places():
    other = [{"venue_address": "川崎市川崎区宮本町1", "place": "川崎区"}]
    assert facts(event_location=other, date_list=[day("2027-01-09")])["venue"] is None


@pytest.mark.parametrize(
    "notes",
    [
        ("高津市民館で実施。", "川崎アゼリア広報コーナーで実施。1月29日は午後1時から展示開始。"),
        ("高津市民館", "宮前市民館"),
        ("高津区コース ※荒天時は延期", "世田谷区コース"),
    ],
)
def test_a_place_in_the_note_of_another_day_leaves_no_single_address_or_position(notes):
    found = facts(date_list=[day("2027-01-09", note=notes[0]), day("2027-01-29", note=notes[1])])
    assert (found["venue"], found["address"], found["latitude"]) == ("高津市民館ほか", None, None)


def test_the_venue_is_unknown_when_every_day_is_somewhere_else_than_the_address():
    found = facts(date_list=[day(on, note="会場：宮前市民館") for on in ("2027-01-09", "2027-01-23")])
    assert (found["venue"], found["address"], found["latitude"]) == (None, None, None)


def test_a_place_named_in_the_note_does_not_contradict_an_address_without_a_name():
    found = facts(place_adr="川崎市高津区溝口1-4-1", date_list=[day("2027-01-09", note="【会場】情報文化センター")])
    assert (found["address"], found["venue"]) == ("川崎市高津区溝口1-4-1", None)


def test_the_address_of_the_office_for_enquiries_is_not_where_an_event_at_several_facilities_is_held():
    found = facts(place="川崎区", place_adr="川崎市川崎区宮本町1番地（事務局）　市内の見学受入れ可能な保育施設")
    assert (found["address"], found["latitude"], found["area"]) == (None, None, "kawasaki")
    assert found["venue"] == "市内の見学受入れ可能な保育施設"


def test_a_childrens_center_in_the_title_is_not_the_venue_when_the_answer_gives_that_center_another_address():
    at_home = event(
        title="下平間こども文化センター「工作」", place="幸区", place_adr="川崎市幸区鹿島田1-1 下平間こども文化センター"
    )
    away = event(title="下平間こども文化センター「レールパーク」", place="幸区", place_adr="川崎市幸区下平間70-9")
    events, _ = reduced([at_home, away | {"created_date": "2026-05-01 00:00:00"}])
    assert {found["name"]: found["venue"] for found in events} == {
        "下平間こども文化センター「工作」": "下平間こども文化センター",
        "下平間こども文化センター「レールパーク」": None,
    }


def test_the_address_most_events_of_a_childrens_center_share_is_the_address_of_that_center():
    rows = [
        event(
            title=f"日進町こども文化センター「{name}」",
            place="川崎区",
            place_adr="川崎市川崎区堤根34-15",
            created_date=f"2026-05-01 00:00:0{number}",
        )
        for number, name in enumerate(("工作", "遊び"))
    ]
    assert {found["venue"] for found in reduced(rows)[0]} == {"日進町こども文化センター"}
    assert reduced(rows[:1])[0][0]["venue"] is None


def test_a_position_outside_the_ward_of_the_address_is_dropped_and_the_event_stays():
    for wrong in ((35.6180, 139.5000), (0.0, 0.0), (None, None), ("不明", "不明")):
        found = facts(place_lat=wrong[0], place_lon=wrong[1])
        assert (found["latitude"], found["longitude"]) == (None, None)


def test_the_source_page_is_the_events_own_page_when_a_public_office_runs_it_and_else_the_page_of_the_app():
    page = "https://www.city.kawasaki.jp/takatsu/page/0000144966.html"
    assert record(open_url=page).source_url == page
    assert record().source_url == ABOUT


def test_a_form_is_where_to_apply_and_not_the_page_of_the_event():
    found = record(rel_list=[{"rel_url": "https://forms.gle/abc"}])
    assert (found.official_url, found.application_url) == (None, "https://forms.gle/abc")
    applied = record(entry_list=[{"entry_url": "https://www.example.jp/apply"}])
    assert applied.application_url == "https://www.example.jp/apply"


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, "scheduled"),
        ({"title": "【中止】コンサート"}, "cancelled"),
        ({"title": "コンサート（延期）"}, "postponed"),
        ({"status": "中止"}, "cancelled"),
        ({"status": "下書き"}, "unknown"),
    ],
)
def test_the_state_comes_from_the_title_and_the_app(changes, status):
    assert facts(**changes)["status"] == status


def test_the_name_does_not_carry_the_mark_of_a_cancelled_event():
    assert facts(title="【中止】コンサート")["name"] == "コンサート"


@pytest.mark.parametrize(
    ("changes", "category"),
    [
        ({"title": "みんなの集まり", "type1": "祭り,食", "target": "指定なし"}, "festival"),
        ({"title": "みんなの集まり", "type1": "学び・講座", "target": "指定なし"}, "exhibition-workshop"),
        ({"title": "みんなの集まり", "type1": "子ども・子育て,食", "target": "指定なし"}, "kids"),
        ({"title": "観梅会", "type1": "音楽,子ども・子育て,祭り,食", "target": "指定なし"}, "festival"),
        ({"title": "観梅会", "type1": "音楽,子ども・子育て", "target": "小学生,社会人,高齢者"}, "music-culture"),
        (
            {"title": "おりがみの日", "type1": "文化・芸術", "place_adr": "川崎市高津区溝口1-1 高津こども文化センター"},
            "kids",
        ),
        ({"title": "保育のお仕事見学会", "type1": "子ども・子育て", "target": "大学生,社会人"}, "it-business"),
        ({"title": "みんなの集まり", "type1": "防災・防犯", "target": "指定なし"}, "other"),
        ({"title": "ピアノコンサート", "type1": "食", "target": "指定なし"}, "music-culture"),
    ],
)
def test_the_category_comes_from_the_name_and_then_from_the_kinds_the_city_chose(changes, category):
    assert facts(**changes)["category"] == category


def test_midnight_to_midnight_means_that_no_time_was_entered():
    for end in ("00:00:00", "23:55:00"):
        [session] = sessions([day("2027-01-09", "00:00:00", end)], "催し")
        assert (session.start, session.end) == (None, None)


def test_the_opening_hours_of_a_childrens_center_are_not_the_time_of_an_event():
    whole_day = [day("2027-01-09", "09:30:00", "18:00:00")]
    assert facts(title="菅こども文化センター おりがみの日", date_list=whole_day)["sessions"][0][2:4] == [None, None]


def test_no_time_is_shown_when_the_note_names_several_performances():
    note = "1回目・開演13:30(開場13:00) / 2回目・開演16:00(開場15:30)"
    [session] = sessions([day("2027-01-10", "13:00:00", "17:00:00", note)], "サイエンスショー")
    assert (session.start, session.end) == (None, None)


def test_a_week_or_more_of_days_in_a_row_becomes_one_period_and_fewer_stay_single_days():
    assert spans(daily("2027-01-18", "2027-01-29")) == [("01-18", "01-29", True)]
    assert len(spans(daily("2027-01-18", "2027-01-22"))) == 5


def test_closed_days_named_in_the_note_split_the_period():
    note = "科学館で実施。1月12日（火曜日）、18日（月曜日）休館"
    assert spans(daily("2027-01-07", "2027-01-24", note=note)) == [
        ("01-07", "01-11", True),
        ("01-13", "01-17", True),
        ("01-19", "01-24", True),
    ]
    over_new_year = daily("2026-12-20", "2027-01-31", note="※12月29日～1月3日休室\r\n※観覧無料")
    assert spans(over_new_year) == [("12-20", "12-28", True), ("01-04", "01-31", True)]


def test_days_in_a_row_are_reduced_to_the_weekday_the_note_names():
    note = "2月4日、11日を除く、毎週木曜日。全4回"
    assert spans(daily("2027-01-21", "2027-02-25", note=note), "作品を作ろう") == [
        ("01-21", "01-21", True),
        ("01-28", "01-28", True),
        ("02-18", "02-18", True),
        ("02-25", "02-25", True),
    ]


@pytest.mark.parametrize(
    "note",
    [
        "毎週木曜日。全9回",
        "土・日・祝日は除く（時間帯は施設により多少前後します）",
        "※荒天時は翌週水曜に延期",
        "開催スクール申込画面にて確認ください。",
        "第2水曜日",
        "金・土のみ",
        "木金土開催",
        "日のみ",
        "隔週で開催",
        "2/9(火)雨天の場合休止",
        "2/9は昼休みあり",
        "2/15(月)開催(月曜休館)",
        "2/11(木・祝)は開館し翌日休館",
        "2/9以外休館",
        "2/9 14:00～ギャラリートーク",
        "2/9、2/16、4/20",
        "全4回 2/9、2/16、2/23",
        "月曜休館",
        "表示は3月12日ですが、3月19日まで展示しています。",
        "詳細はチラシをご覧ください",
        "2月1日から3月12日まで休館",
        "2/1～2/20 月曜休館",
        "2/1～2/20 祝日休館",
    ],
)
def test_a_period_whose_real_days_cannot_be_read_for_certain_says_so(note):
    assert spans(daily("2027-02-01", "2027-03-12", note=note)) == [("02-01", "03-12", False)]


@pytest.mark.parametrize(
    "note",
    [
        "",
        "10:00～17:00",
        "10時から17時まで（入館は16時30分まで）",
        "※観覧無料\r\n予約不要、入退場自由",
        "美術館で開催",
        "2/1～3/12",
        "2月1日から3月12日まで",
        "3月12日（金）は15時まで",
    ],
)
def test_every_day_is_certain_only_when_all_of_the_note_is_about_something_else_than_days(note):
    assert spans(daily("2027-02-01", "2027-03-12", note=note)) == [("02-01", "03-12", True)]


@pytest.mark.parametrize(
    ("note", "days"),
    [
        ("2/4(木)、2/18(木)、2/25(木)", ["02-04", "02-18", "02-25"]),
        ("2月4日、18日、25日", ["02-04", "02-18", "02-25"]),
        ("2027年2月4日（木）、18日（木）", ["02-04", "02-18"]),
        ("①2/4 ②2/18", ["02-04", "02-18"]),
        ("2/9のみ開館", ["02-09"]),
        ("2/3～2/5、2/9", ["02-03", "02-04", "02-05", "02-09"]),
    ],
)
def test_a_run_of_days_is_reduced_to_the_dates_the_note_lists(note, days):
    assert spans(daily("2027-02-01", "2027-03-12", note=note)) == [(on, on, True) for on in days]


def test_dates_listed_with_hours_of_their_own_do_not_take_over_the_hours_of_the_run():
    listed = "2/4(木)14:00～16:00\n2/18(木)14:00～16:00"
    found = sessions(daily("2027-02-01", "2027-03-12", note=listed), "展覧会")
    assert [(session.start, session.end) for session in found] == [(None, None)] * 2
    same = sessions(daily("2027-02-01", "2027-03-12", note=listed.replace("14:00～16:00", "10:00～12:00")), "展覧会")
    assert [(session.start, session.end) for session in same] == [("10:00", "12:00")] * 2


@pytest.mark.parametrize("note", ["1/9(土)雨天の場合休止", "1/9は昼休みあり", "1/9以外休館"])
def test_a_day_is_not_taken_out_by_a_closing_that_is_only_possible_or_means_something_else(note):
    assert spans([day("2027-01-09", note=note)]) == [("01-09", "01-09", True)]


def test_an_event_whose_every_day_is_called_off_in_the_note_stays_as_a_period_with_unknown_days():
    rows = [day(on, note="1/9～1/23は休館") for on in ("2027-01-09", "2027-01-23")]
    assert spans(rows) == [("01-09", "01-23", False)]


def test_a_course_on_every_day_for_weeks_is_a_period_with_unknown_days():
    assert spans(daily("2027-02-12", "2027-03-19"), "シニアの健康講座") == [("02-12", "03-19", False)]


def test_a_run_that_ends_on_the_same_date_a_year_later_is_a_slip_in_the_year_and_means_the_first_day():
    assert spans(daily("2027-01-17", "2028-01-17"), "お正月バトル") == [("01-17", "01-17", True)]


def test_a_day_off_named_in_the_note_is_taken_out_of_weekly_dates():
    note = "火曜日　全3回\r\n2/23（火）はお休み\r\n予備日：3/16（火）"
    rows = [day(on, note=note) for on in ("2027-02-09", "2027-02-16", "2027-02-23", "2027-03-02")]
    assert [first for first, _, _ in spans(rows)] == ["02-09", "02-16", "03-02"]


def test_dates_listed_in_the_note_win_when_their_number_is_the_number_of_times_it_is_held():
    note = "木曜日　全3回\r\n12/10、1/14、1/28　（予備日　3/25）\r\n年末年始：12/31（木）、1/7（木）はお休み"
    rows = [day(on, note=note) for on in ("2026-12-31", "2027-01-07", "2027-01-14", "2027-01-21", "2027-01-28")]
    assert [first for first, _, _ in spans(rows)] == ["01-14", "01-28"]


def test_dates_in_the_note_that_the_answer_does_not_have_change_nothing():
    rows = [day("2027-01-13", note="※開催日：7月22日、8月26日、9月30日")]
    assert spans(rows) == [("01-13", "01-13", True)]
    more = [day("2027-01-21", note="3月18日木曜日午前10時からも開催します。")]
    assert spans(more) == [("01-21", "01-21", True)]


def test_a_free_view_said_only_in_the_note_makes_an_event_free():
    rows = [day("2027-01-09", note="※12月29日～1月3日休室\r\n※観覧無料")]
    assert (facts(date_list=rows)["free"], facts()["free"]) == (True, None)
