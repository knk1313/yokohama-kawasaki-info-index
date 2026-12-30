import pytest

from info_pipeline.texts import NOT_LISTED, clean_address, event_name, fee_of, tidy_closed, tidy_hours, tidy_text


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("第3月曜日（施設点検日）、年末年始", "第3月曜日、年末年始"),
        ("毎月第三月曜日", "第3月曜日"),
        ("第1月曜日（祝日の場合は翌日）年末年始", "第1月曜日（祝日の場合は翌日）、年末年始"),
        ("第2月曜日。この日が祝日の場合はその翌日", "第2月曜日（祝日の場合は翌日）"),
        ("年末年始 12月28日～1月4日", "年末年始（12月28日〜1月4日）"),
        ("", None),
    ],
)
def test_closed_days_are_said_in_one_way_and_keep_the_mark_between_two_of_them(said, shown):
    assert tidy_closed(said) == shown


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("神奈川県川崎市幸区南幸町２丁目38-1 諏訪公園", "川崎市幸区南幸町2丁目38-1 諏訪公園"),
        ("川崎市川崎区港町1,2丁目", "川崎市川崎区港町1,2丁目"),
        ("川崎市高津区溝口1－4－1ノクティ", "川崎市高津区溝口1-4-1 ノクティ"),
        ("横浜市中区山下町60-1B（プラウド山下）", "横浜市中区山下町60-1B（プラウド山下）"),
        ("横浜市中区山下町60-1(プラウド山下)", "横浜市中区山下町60-1（プラウド山下）"),
        ("川崎市多摩区菅3-1-1 K・Tプラザビル5階", "川崎市多摩区菅3-1-1 K・Tプラザビル5階"),
        ("横浜市中区山下町60-1BUILDING", "横浜市中区山下町60-1 BUILDING"),
    ],
)
def test_an_address_loses_the_prefecture_and_is_set_apart_from_a_building_but_not_from_a_second_block(said, shown):
    assert clean_address(said) == shown


def test_hours_use_24_hour_clocks():
    assert tidy_hours("午前9時から午後9時まで") == "9:00〜21:00"
    assert tidy_hours("9時30分～正午") == "9:30〜12:00"


def test_marks_and_pictures_around_the_name_of_an_event_are_dropped():
    assert event_name("🎍新春コンサート(全2回)") == "新春コンサート（全2回）"


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("冬の教室 参加者募集", "冬の教室"),
        ("冬の教室参加者大募集！！", "冬の教室"),
        ("「冬の教室」の参加者を募集しています♪", "「冬の教室」"),
        ("参加者募集", "参加者募集"),
        ("参加者募集のコツを学ぶ講座", "参加者募集のコツを学ぶ講座"),
        ("出演者募集", "出演者募集"),
    ],
)
def test_the_call_for_people_to_take_part_at_the_end_is_not_the_name_of_an_event(name, shown):
    assert event_name(name) == shown


@pytest.mark.parametrize(
    ("name", "listed"),
    [
        ("歴史ウォーキング参加者募集", True),
        ("トレーニング室利用者募集!!", False),
        ("出演団体・実行委員大募集！", False),
        ("冬の教室 追加募集中", False),
        ("舞岡 休館日", False),
    ],
)
def test_only_a_call_for_people_to_take_part_is_an_event_and_other_calls_are_notices(name, listed):
    assert (NOT_LISTED.search(event_name(name)) is None) is listed


@pytest.mark.parametrize(
    ("fee", "free", "shown"),
    [
        ("無料", True, None),
        ("参加費：無料（要予約）", True, None),
        ("無料 ※事前申込制", True, None),
        ("無料（材料費込み）", True, None),
        ("0円", True, None),
        ("500円", False, "500円"),
        ("￥4,000（受講料、テキスト代）", False, "4,000円（受講料、テキスト代）"),
        ("＊費用＊\n￥4,000（受講料）", False, "4,000円（受講料）"),
        ("入館料のみ\n大人：200円", False, "入館料のみ"),
        ("3.300円", False, "3,300円"),
        ("", None, None),
        ("詳しくはお問い合わせください", None, None),
    ],
)
def test_a_fee_is_free_or_an_amount_said_in_one_way(fee, free, shown):
    assert fee_of("新春コンサート", fee) == (free, shown)


@pytest.mark.parametrize(
    ("fee", "shown"),
    [
        ("無料(材料費500円)", "無料（材料費500円）"),
        ("無料。材料費500円", "無料。材料費500円"),
        ("参加無料。ただし教材費1,000円", "参加無料。ただし教材費1,000円"),
        ("無料(要入館料300円)", "無料（要入館料300円）"),
        ("無料(一部有料)", "無料（一部有料）"),
        ("無料\nただし材料費500円", "無料。ただし材料費500円"),
        ("観覧無料、体験は300円", "観覧無料、体験は300円"),
        (f"観覧無料。\n{'前売り券と当日券があり、' * 4}2,000円", "観覧無料（ほかに費用がかかる場合あり）"),
        ("基本無料ですがブースによっては参加費がかかります。", "基本無料ですがブースによっては参加費がかかります。"),
    ],
)
def test_an_event_with_anything_else_to_pay_is_not_called_free(fee, shown):
    assert fee_of("新春コンサート", fee) == (None, shown)


@pytest.mark.parametrize(
    "fee",
    [
        "交流会の参加費1,000円",
        "交流会（19:30）の参加を希望する場合は、現地で500円いただきます。",
        "懇親会のみ有料",
        "一部ワークショップは有料",
        "第2回のみ500円",
    ],
)
def test_an_event_where_only_a_part_costs_money_is_neither_free_nor_paid_and_says_what_costs(fee):
    assert fee_of("新春マッチング展", fee) == (None, fee)


def test_the_fee_of_a_party_is_the_fee_of_an_event_that_is_the_party():
    assert fee_of("市民交流会", "交流会の参加費1,000円") == (False, "交流会の参加費1,000円")


def test_a_title_that_says_free_counts_only_where_nothing_is_said_of_the_fee():
    assert fee_of("カウンセリング【無料・要予約】") == (True, None)
    assert fee_of("カウンセリング【無料・要予約】", "資料代500円") == (False, "資料代500円")


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("徒歩５分", "徒歩5分"),
        ("１歳～３歳児", "1歳〜3歳児"),
        ("1歳~3歳児", "1歳〜3歳児"),
        ("ＪＡＺＺコンサート　ＶＯＬ．２", "JAZZコンサート VOL.2"),
        ("わっ!ふる", "わっ！ふる"),
        ("ほんと?(全2回)", "ほんと？（全2回）"),
        ("10：00～12：00", "10:00〜12:00"),
        ("ｴｱﾛ＆ﾖｶﾞ", "エアロ&ヨガ"),
        ("市民館 (大ホール) 2階", "市民館（大ホール） 2階"),
        ("  改行\r\nも　空白 ", "改行 も 空白"),
    ],
)
def test_digits_and_letters_are_narrow_and_marks_are_wide_in_japanese_text(said, shown):
    assert tidy_text(said) == shown
    assert tidy_text(shown) == shown


def test_marks_stay_narrow_where_no_japanese_is_written():
    assert tidy_text("Let’s sing！ (Part ２)") == "Let’s sing! (Part 2)"
    assert tidy_text("９：００～１７：００") == "9:00〜17:00"


def test_signs_that_only_look_like_letters_and_marks_between_words_are_left_as_written():
    assert tidy_text("①折り紙　②工作…定員：10名／㈱会館") == "①折り紙 ②工作…定員：10名／㈱会館"
