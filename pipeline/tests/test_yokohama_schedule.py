from datetime import date, time

import pytest

from info_pipeline.adapters.yokohama_schedule import days_in, held, held_in_table, hours_in

JAN_9 = date(2027, 1, 9)


def days(text: str, first: date, last: date) -> list[str] | None:
    found = days_in(text, first, last)
    return None if found is None else [f"{day.starts_on:%m-%d}" for day in found]


def test_reads_one_session_from_each_line_of_the_schedule_cell():
    cell = "2027年1月26日(火) 13時00分 から 15時00分 まで\n2027年2月23日(火)\n 13時00分\n から 15時00分 まで"
    assert [(d.starts_on, d.ends_on, d.start, d.end, d.days_known) for d in held_in_table(cell)] == [
        (date(2027, 1, 26), date(2027, 1, 26), time(13), time(15), True),
        (date(2027, 2, 23), date(2027, 2, 23), time(13), time(15), True),
    ]


def test_reads_days_listed_without_hours():
    assert [d.starts_on.day for d in held_in_table("2027年1月7日(木)\n2027年1月14日(木)")] == [7, 14]


def test_a_period_in_the_schedule_cell_has_no_known_days():
    (period,) = held_in_table("2026年11月23日(月) から 2027年2月7日(日) まで")
    assert (period.starts_on, period.ends_on, period.days_known) == (date(2026, 11, 23), date(2027, 2, 7), False)


@pytest.mark.parametrize("cell", ["未定", "", "2027年1月7日(木) 予定", "2027年2月30日(火)"])
def test_a_schedule_cell_that_is_not_fully_understood_is_an_error_and_not_an_empty_schedule(cell):
    with pytest.raises(ValueError):
        held_in_table(cell)


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("09:45～10:45", (time(9, 45), time(10, 45))),
        ("【木曜】14:00～14:50", (time(14), time(14, 50))),
        ("毎週木曜日(祝日を省く)\n10:00～12:00", (time(10), time(12))),
        ("10時～15時(受付最終14時半)", (time(10), time(15))),
        ("午前9時～正午", (time(9), time(12))),
        ("午後1時～3時", (time(13), time(15))),
        ("令和9年1月15日(金)10時半から11時半", (time(10, 30), time(11, 30))),
        ("1/8(金)\n午前10時～", (time(10), None)),
        ("13:30開場/14:00開演", (time(14), None)),
        ("開場15:30 開演16:00 全自由席 要予約", (time(16), None)),
        ("14時から開演", (time(14), None)),
        ("14:00～16:00(13:30開場)", (time(14), time(16))),
        ("2027年1月17日(日)10時30分～12時頃", (time(10, 30), time(12))),
        ("2027-1-16(土) 10:00 - 11:30", (time(10), time(11, 30))),
        ("毎月(8月を除く)第2土曜日 12:10～12:50", (time(12, 10), time(12, 50))),
        ("午前10時～11時30分 多目的ホールにて", (time(10), time(11, 30))),
        ("(1)10:00～12:30", (time(10), time(12, 30))),
        ("1月8日(金)14時～16時、テーマ:江戸時代を4つに分けて考える", (time(14), time(16))),
        ("時間:10:00～11:30 申込は電話で", (time(10), time(11, 30))),
        ("開催時間 10:00～11:30 小さな音楽会です", (time(10), time(11, 30))),
    ],
)
def test_reads_the_hours_when_the_note_gives_exactly_one_session(note, expected):
    assert hours_in(note) == expected


@pytest.mark.parametrize(
    "note",
    [
        "毎週火曜日 全10回 【A】9:20～10:20 【B】10:35～11:35",
        "18:10～17:40",
        "1月9日(土) 午後 13:00 ドアオープン 15:30 クローズ",
        "【持ち物】飲み物 受付初日11日(金)は14時からお電話にて受付。翌日以降は9時から受付",
        "受付 9:00～12:00",
        "1時～3時",
        "",
    ],
)
def test_leaves_the_hours_out_when_there_are_several_or_they_are_not_the_session(note):
    assert hours_in(note) == (None, None)


@pytest.mark.parametrize(
    "note",
    [
        "問合せ 9:00～17:00",
        "募集開始 12/1 10:00～",
        "抽選 1月5日10:00～",
        "先着順 1/4 10:00～",
        "12月1日(火)10時～ 直接または TEL で",
        "9:30～受け付けます",
        "昼休み 12:00～13:00",
        "駐車場 9:00～21:00",
        "開館時間 9:00～21:00",
        "申込み 時間:9:00～17:00",
        "【問合せ】\n時間 9:00～17:00",
        "事務室にて 9:00～17:00",
        "休憩 時間 12:00～13:00",
    ],
)
def test_takes_no_hours_when_the_words_around_them_are_not_understood_and_no_label_says_they_are_the_session(note):
    assert hours_in(note) == (None, None)


@pytest.mark.parametrize(
    ("note", "start"),
    [
        ("1/9(土) 10:00～11:00", time(10)),
        ("10:00～11:00", time(10)),
        ("毎月第2土曜日 10:00～11:00", time(10)),
        ("1/4(月) 10:00～11:00", None),
        ("1/9(日) 10:00～11:00", None),
        ("2026年1月9日 10:00～11:00", None),
        ("毎週月曜日 10:00～11:00", None),
        ("時間:10:00～11:00 結果は1/20に発表", None),
    ],
)
def test_the_hours_of_a_note_about_another_day_are_not_the_hours_of_the_event(note, start):
    (session,) = held("2027年1月9日(土)", "", note, None)
    assert session.start == start


def test_hours_given_for_only_one_of_the_days_are_not_spread_over_the_others():
    found = held("2027年1月9日(土)\n2027年1月16日(土)", "", "1/9(土) 10:00～11:00", None)
    assert [(d.starts_on.day, d.start) for d in found] == [(9, None), (16, None)]


@pytest.mark.parametrize(
    ("note", "first", "last", "expected"),
    [
        ("1月9日(土)、16日(土)", JAN_9, date(2027, 1, 16), ["01-09", "01-16"]),
        ("全3回 1/9,1/16,1/23 10:00～11:00", JAN_9, date(2027, 1, 23), ["01-09", "01-16", "01-23"]),
        (
            "1月12・26日・2月2・16日・3月2・16日(火)14:00～15:00(全6回)",
            date(2027, 1, 12),
            date(2027, 3, 16),
            ["01-12", "01-26", "02-02", "02-16", "03-02", "03-16"],
        ),
        ("12/19 1/9 1/23", date(2026, 12, 19), date(2027, 1, 23), ["12-19", "01-09", "01-23"]),
        (
            "1/29(金) 15時～豆洗い\n1/30(土) 9時～味噌づくり",
            date(2027, 1, 29),
            date(2027, 1, 30),
            ["01-29", "01-30"],
        ),
        (
            "1日目:1月18日(月) 15:00～17:00の間(所用時間約15分)\n2日目:1月19日(火) (1)9:15～12:45 (2)13:30～17:00",
            date(2027, 1, 18),
            date(2027, 1, 19),
            ["01-18", "01-19"],
        ),
        ("第2・4木曜日(全4回)", date(2027, 1, 14), date(2027, 2, 25), ["01-14", "01-28", "02-11", "02-25"]),
        ("毎週土曜日 全3回", JAN_9, date(2027, 1, 23), ["01-09", "01-16", "01-23"]),
        ("1/9(土)10:00～、1/16(土)10:00～", JAN_9, date(2027, 1, 16), ["01-09", "01-16"]),
        ("1月9日(土)、16日(土) 10:00～", JAN_9, date(2027, 1, 16), ["01-09", "01-16"]),
        (
            "第1回 1/9(土) 10:00～12:00 茶碗\n第2回 1/16(土) 10:00～12:00 湯のみ",
            JAN_9,
            date(2027, 1, 16),
            ["01-09", "01-16"],
        ),
    ],
)
def test_days_the_note_spells_out_replace_the_period(note, first, last, expected):
    assert days(note, first, last) == expected


def test_two_sessions_on_one_day_stay_two_sessions():
    note = "2027-01-07-17-20-18-20 18-45-19-45\n2027-01-14-17-20-18-20 18-45-19-45"
    found = days_in(note, date(2027, 1, 7), date(2027, 1, 14))
    assert found is not None
    assert [(d.starts_on.day, d.start, d.end) for d in found] == [
        (7, time(17, 20), time(18, 20)),
        (7, time(18, 45), time(19, 45)),
        (14, time(17, 20), time(18, 20)),
        (14, time(18, 45), time(19, 45)),
    ]


@pytest.mark.parametrize(
    "note",
    [
        "毎週火曜日",
        "毎週火曜日 年末年始、祝日 を除く",
        "毎月第1・第3水曜日",
        "隔週土曜日 全2回",
    ],
)
def test_a_repeating_rule_without_a_matching_count_keeps_the_period_because_real_schedules_have_exceptions(note):
    assert days(note, date(2027, 1, 5), date(2027, 3, 30)) is None


def test_a_repeating_rule_whose_count_does_not_match_keeps_the_period():
    assert days("毎週火曜日 全10回", date(2027, 1, 12), date(2027, 3, 23)) is None


@pytest.mark.parametrize(
    "note",
    [
        "1/9(土)、1/16(日)",
        "1/9,1/15",
        "1/9、1/16 雨天の場合は1/17",
        "1/9、1/16(予定)",
        "1/9(土)～1/16(土)",
        "1/9(土)から1/16(土)",
        "全3回 1/9、1/16",
        "1/9(土) 開講\n1/16(土) 休み",
        "2026年1月9日、2026年1月16日",
        "開館時間中実施 平日 9:00～21:00 土日祝 9:00～18:00",
        "10:00～16:00",
        "開館時間のみ閲覧可能です。",
    ],
)
def test_a_note_that_is_not_understood_to_the_last_word_keeps_the_period(note):
    assert days(note, JAN_9, date(2027, 1, 16)) is None


@pytest.mark.parametrize(
    "note",
    [
        "1月9日(土)から\n1月30日(土)まで",
        "1月9日(土)より毎週土曜日\n1月30日(土)最終回",
        "1月9日(土)スタート\n1月30日(土)まで毎週土曜",
        "1/9(土)初日\n1/30(土)最終日",
        "1/9(土) 搬入\n1/30(土) 搬出",
        "1/9(土) 10:00～\n1/30(土)",
        "1/9(土)10:00～1/30(土)",
        "1/9(土)10:00～/1/30(土)",
        "令和9年1月9日(土)10時～令和9年1月30日(土)",
        "1/9(土) 10時スタート\n1/30(土)",
        "1/9(土) 10:00～12:00 飾りつけ\n1/30(土) 10:00～12:00 片づけ",
        "第1回 1/9(土) 茶碗\n1/30(土) 湯のみ",
        "第1回 1/9(土)から毎週\n第2回 1/30(土)",
    ],
)
def test_two_dated_lines_that_may_be_the_first_and_last_day_of_a_period_keep_the_period(note):
    assert days(note, JAN_9, date(2027, 1, 30)) is None


def test_a_theme_beside_each_date_is_let_through_when_the_days_leave_no_gap_or_the_sessions_are_numbered():
    first, last = date(2027, 1, 29), date(2027, 1, 30)
    assert days("1/29(金) 豆洗い\n1/30(土) 味噌づくり", first, last) == ["01-29", "01-30"]
    assert days("(1) 1/9(土) 茶碗\n(2) 1/30(土) 湯のみ", JAN_9, last) == ["01-09", "01-30"]
    assert days("1/9(土) 茶碗\n1/30(土) 湯のみ", JAN_9, last) is None


def test_a_period_with_an_unread_note_shows_no_hours_since_they_need_not_hold_on_every_day():
    (period,) = held(
        "2027年1月16日(土) から 2027年2月3日(水) まで", "10時00分 から 18時00分 まで", "休館日は異なります", None
    )
    assert (period.start, period.days_known) == (None, False)


def test_a_period_dated_by_its_note_takes_the_hours_from_the_hours_cell():
    found = held(
        "2027年1月9日(土) から 2027年1月16日(土) まで", "10時00分 から 11時00分 まで", "1月9日(土)、16日(土)", None
    )
    assert [(d.starts_on.day, d.start, d.end) for d in found] == [(9, time(10), time(11)), (16, time(10), time(11))]


def test_days_that_stop_short_of_the_listed_period_are_not_taken_as_the_whole_schedule():
    listed = (date(2027, 1, 7), date(2027, 1, 14))
    (period,) = held("2027年1月7日(木)", "", "全2回", listed)
    assert (period.starts_on, period.ends_on, period.days_known) == (*listed, False)
    assert len(held("2027年1月7日(木)", "", "2027-01-07-17-20-18-20\n2027-01-14-17-20-18-20", listed)) == 2


def test_hours_in_the_schedule_cell_win_over_the_note():
    (session,) = held("2027年1月27日(水) 13時30分 から 14時30分 まで", "", "毎月第4月曜日 13:30～15:30開催", None)
    assert (session.starts_on, session.end) == (date(2027, 1, 27), time(14, 30))
