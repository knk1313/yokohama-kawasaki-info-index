import json

import pytest

from info_pipeline.adapters.standard_facilities import (
    area_of,
    as_json,
    cell,
    file_on,
    full_width_brackets,
    keyed,
    newest_file,
    position,
    read_table,
    web_page,
)
from info_pipeline.http import FetchResult

PAGE = "https://www.pref.example.jp/docs/index.html"


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-8", "cp932"])
def test_reads_the_csv_in_every_encoding_the_cities_use(encoding):
    assert read_table("ID,名称\n1,中央公園\n".encode(encoding), ["ID", "名称"]) == [{"ID": "1", "名称": "中央公園"}]


def test_reads_line_breaks_inside_a_quoted_cell_and_skips_empty_rows():
    rows = read_table('ID,休園日\r\n1,"公園：無休\n管理事務所：年末年始"\r\n,\r\n'.encode(), ["休園日"])
    assert rows == [{"ID": "1", "休園日": "公園：無休\n管理事務所：年末年始"}]


def test_finds_a_column_however_wide_its_letters_and_spaces_are_written():
    rows = read_table("ＩＤ,名 称\n1,中央公園\n".encode(), ["ID", "名称"])
    assert cell(rows[0], "名称") == "中央公園"


def test_a_missing_column_or_a_file_without_rows_is_an_error_and_not_an_empty_list():
    with pytest.raises(LookupError, match="緯度"):
        read_table("ID,名称\n1,中央公園\n".encode(), ["ID", "緯度"])
    with pytest.raises(LookupError):
        read_table("ID,名称\n".encode(), ["ID"])
    with pytest.raises(LookupError):
        read_table(b"<html>404</html>", ["ID"])


def test_a_row_is_keyed_by_its_id_and_by_its_name_when_the_id_is_empty_or_shared():
    rows = [{"ID": "1", "名称": "東"}, {"ID": "2", "名称": "西"}, {"ID": "2", "名称": "南"}, {"ID": "", "名称": "北"}]
    assert [key for key, _ in keyed(rows)] == ["1", "name:西", "name:南", "name:北"]


def test_takes_the_first_point_of_a_cell_with_two_and_drops_points_outside_the_region():
    assert position("35.53", "139.70") == (35.53, 139.70)
    assert position("35.53 / 35.54", "139.70 / 139.71") == (35.53, 139.70)
    for wrong in (("36.08", "140.20"), ("", ""), (None, "139.70"), ("0.0", "0.0"), ("不明", "不明")):
        assert position(*wrong) == (None, None)


def test_the_area_is_the_ward_or_the_city_when_no_ward_is_written_and_nothing_elsewhere():
    assert area_of("神奈川県川崎市宮前区神木本町2-10-1") == "kawasaki-miyamae"
    assert area_of("横浜市保土ヶ谷区花見台4-2") == "yokohama-hodogaya"
    assert area_of("川崎市内") == "kawasaki"
    assert area_of("神奈川県相模原市中央区1-1") is None


def test_reads_the_first_address_of_a_page_and_nothing_else():
    assert web_page("公式 https://example.com/a、https://example.com/b") == "https://example.com/a"
    assert web_page("なし") is None


def test_names_use_ordinary_letters_and_full_width_brackets():
    assert full_width_brackets("ｽﾎﾟｰﾂ会館(Ａ館)") == "スポーツ会館（A館）"


def test_the_newest_dated_csv_of_the_page_is_used_and_other_files_are_not():
    html = """
      <a href="/documents/1/140007_park_20250815.csv">旧</a>
      <a href="/documents/1/140007_park_20260708.csv">新</a>
      <a href="/documents/1/140007_park_20270101.xlsx">Excel</a>
      <a href="/documents/1/140007_parking_20270101.csv">別のもの</a>
    """
    assert newest_file(html, PAGE, "140007_park") == "https://www.pref.example.jp/documents/1/140007_park_20260708.csv"
    with pytest.raises(LookupError, match="140007_park"):
        newest_file("<a href='/a.csv'>a</a>", PAGE, "140007_park")


@pytest.mark.parametrize(
    ("links", "found"),
    [
        (["/a/992011_event.csv"], "/a/992011_event.csv"),
        (["/a/992011_EVENT.CSV"], None),
        (["/a/992011_event.CSV"], "/a/992011_event.CSV"),
        (["/a/992011_event.csv?ver=2"], "/a/992011_event.csv?ver=2"),
        (["/a/992011_event_20250401.csv", "/a/992011_event-20260401.csv"], "/a/992011_event-20260401.csv"),
        (["/a/992011_event.csv", "/a/992011_event20260401.csv"], "/a/992011_event20260401.csv"),
        (["/a/992011_event.xlsx", "/a/992011_event_old.csv", "/992011_event/x.csv"], None),
    ],
)
def test_a_file_is_found_by_its_name_and_a_date_in_the_name_is_optional_but_the_newest_date_wins(links, found):
    html = "".join(f'<a href="{link}">CSV</a>' for link in links)
    if found is None:
        with pytest.raises(LookupError, match="992011_event"):
            file_on(html, PAGE, "992011_event")
    else:
        assert file_on(html, PAGE, "992011_event") == f"https://www.pref.example.jp{found}"


def test_a_file_named_in_japanese_is_found_however_the_link_writes_it_and_the_name_may_be_a_pattern():
    html = '<a href="/%E3%82%A4%E3%83%99%E3%83%B3%E3%83%88%E4%B8%80%E8%A6%A7R7.csv">a</a>'
    assert file_on(html, PAGE, "イベント一覧.*").endswith("R7.csv")
    html = '<a href="/event_a_20250401.csv">a</a><a href="/event_b_20260401.csv">b</a>'
    assert file_on(html, PAGE, "event.*").endswith("/event_b_20260401.csv")


def test_the_stored_body_is_the_same_whatever_the_order_of_the_facts():
    document = FetchResult("https://example.com/20260708.csv", 200, "text/csv", b"raw")
    first = as_json(document, PAGE, [{"b": 1, "a": "公園"}])
    second = as_json(document, PAGE, [{"a": "公園", "b": 1}])
    assert first.body == second.body
    assert (first.url, first.content_type) == (PAGE, "application/json")
    assert json.loads(first.body) == [{"a": "公園", "b": 1}]
