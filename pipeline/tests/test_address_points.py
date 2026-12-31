import io

import pytest

from info_pipeline.address_points import load_address_points
from info_pipeline.municipalities import Municipalities
from tests.other_areas import FLAT

HEADER = (
    "都道府県名,市区町村名,大字・丁目名,小字・通称名,街区符号・地番,座標系番号,Ｘ座標,Ｙ座標,緯度,経度,"
    "住居表示フラグ,代表フラグ,更新前履歴フラグ,更新後履歴フラグ"
)


def points(*rows: str):
    return load_address_points(io.StringIO("\n".join([HEADER, *rows])))


def lot(city, town, number, latitude, longitude, before="0", after="0") -> str:
    return f"神奈川県,{city},{town},,{number},9,0,0,{latitude},{longitude},1,1,{before},{after}"


@pytest.mark.parametrize(
    "address",
    [
        "神奈川県横浜市中区日本大通二丁目20番地",
        "神奈川県横浜市中区日本大通二丁目２０番地５",
        "神奈川県横浜市中区日本大通2-20",
        "神奈川県横浜市中区日本大通2-20-3 管理棟1階",
        "横浜市中区日本大通２丁目２０番３号",
        "神奈川県横浜市中区日本大通2−20",
        "神奈川県横浜市中区日本大通2‐20",
        "神奈川県横浜市中区日本大通2ー20",
        "神奈川県 横浜市 中区 日本大通2-20",
    ],
)
def test_an_address_is_placed_at_its_lot_however_the_numbers_are_written(address):
    assert points(lot("横浜市中区", "日本大通二丁目", "20", 35.447, 139.642)).locate(address) == (35.447, 139.642)


def test_a_town_without_blocks_uses_its_lot_number_and_the_small_ke_may_differ():
    found = points(
        lot("川崎市麻生区", "大字岡上", "4699", 35.56, 139.48),
        lot("横浜市保土ヶ谷区", "桜ヶ丘四丁目", "4", 35.45, 139.59),
    )
    assert found.locate("川崎市麻生区岡上4699-4") == (35.56, 139.48)
    assert found.locate("神奈川県川崎市麻生区大字岡上4699番地4") == (35.56, 139.48)
    assert found.locate("神奈川県横浜市保土ケ谷区桜ケ丘4丁目4番地") == (35.45, 139.59)


def test_the_same_town_and_lot_in_two_wards_are_told_apart_by_the_ward():
    found = points(
        lot("川崎市川崎区", "本町一丁目", "1", 35.53, 139.70),
        lot("横浜市中区", "本町一丁目", "1", 35.45, 139.64),
        lot("横浜市鶴見区", "本町通一丁目", "1", 35.50, 139.68),
    )
    assert found.locate("川崎市川崎区本町1-1") == (35.53, 139.70)
    assert found.locate("横浜市中区本町1-1") == (35.45, 139.64)
    assert found.locate("横浜市鶴見区本町通1-1") == (35.50, 139.68)


def test_an_address_that_names_only_the_city_gets_no_point_because_wards_share_the_names_of_towns():
    found = points(lot("横浜市中区", "本町一丁目", "1", 35.45, 139.64))
    assert found.locate("横浜市本町1-1") is None
    assert not found.covers("横浜市本町1-1")


@pytest.mark.parametrize(
    "address",
    [
        "神奈川県横浜市中区日本大通二丁目",
        "神奈川県横浜市中区日本大通二丁目21番地",
        "神奈川県横浜市中区日本大通",
        "神奈川県横浜市中区日本大通三丁目20番地",
        "神奈川県横浜市西区日本大通二丁目20番地",
        "神奈川県横浜市中区日本大通二丁目外20番地",
        "",
    ],
)
def test_an_address_known_only_to_its_town_gets_no_point_since_the_middle_of_a_town_can_be_a_kilometre_off(address):
    assert points(lot("横浜市中区", "日本大通二丁目", "20", 35.447, 139.642)).locate(address) is None


def test_a_lot_split_by_roads_is_placed_at_its_middle_and_one_spread_over_500_metres_gets_no_point():
    split = points(*(lot("横浜市中区", "日本大通二丁目", "20", latitude, 139.642) for latitude in (35.460, 35.462)))
    assert split.locate("神奈川県横浜市中区日本大通二丁目20番地") == pytest.approx((35.461, 139.642))
    spread = points(*(lot("横浜市中区", "山手町二丁目", "1", latitude, 139.642) for latitude in (35.460, 35.466)))
    assert spread.locate("神奈川県横浜市中区山手町2-1-6") is None


def test_outside_the_numbered_blocks_a_point_is_used_only_while_it_stands_for_three_lots_or_fewer():
    def shared_by(count: int, town: str):
        return points(*(lot("横浜市中区", town, str(100 + n), 35.44, 139.65) for n in range(count)))

    assert shared_by(3, "山手町").locate("神奈川県横浜市中区山手町100番地1") == (35.44, 139.65)
    assert shared_by(4, "山手町").locate("神奈川県横浜市中区山手町100番地1") is None
    assert shared_by(4, "本牧町二丁目").locate("神奈川県横浜市中区本牧町2-100") == (35.44, 139.65)


def test_a_lot_the_ministry_marks_as_removed_is_not_used():
    kept = lot("横浜市中区", "日本大通二丁目", "21", 35.45, 139.64)
    for removed in ({"after": "3"}, {"before": "3"}):
        found = points(kept, lot("横浜市中区", "日本大通二丁目", "20", 35.44, 139.64, **removed))
        assert found.locate("横浜市中区日本大通2-20") is None
        assert found.locate("横浜市中区日本大通2-21") == (35.45, 139.64)


def test_the_number_of_an_unknown_block_is_not_taken_for_a_lot_of_the_town_with_the_same_name():
    found = points(lot("横浜市中区", "山手町", "3", 35.44, 139.65))
    assert found.locate("神奈川県横浜市中区山手町3丁目5番地") is None
    assert found.locate("神奈川県横浜市中区山手町3丁目") is None
    assert found.locate("神奈川県横浜市中区山手町3番地") == (35.44, 139.65)


def test_a_file_tells_which_wards_it_covers_and_one_without_any_of_them_is_refused():
    found = points(lot("横浜市中区", "山手町", "3", 35.44, 139.65))
    assert found.covers("神奈川県横浜市中区本町1-1")
    assert not found.covers("神奈川県川崎市川崎区宮本町1")
    with pytest.raises(ValueError):
        points(lot("鎌倉市", "御成町", "18", 35.319, 139.546))


def test_a_file_in_another_layout_is_refused():
    with pytest.raises(ValueError):
        load_address_points(io.StringIO("緯度,経度\n35,139"))


def test_in_an_area_without_wards_the_lots_are_kept_by_city_and_the_county_may_be_left_out_of_the_address():
    rows = [
        lot("つくば市", "研究学園一丁目", "1", 36.08, 140.07),
        lot("稲敷郡阿見町", "中央一丁目", "1", 36.03, 140.21),
        lot("土浦市", "大和町", "9", 36.07, 140.20),
    ]
    found = load_address_points(io.StringIO("\n".join([HEADER, *rows])), Municipalities(FLAT))
    assert found.locate("茨城県つくば市研究学園1-1-1") == (36.08, 140.07)
    assert found.locate("茨城県稲敷郡阿見町中央1-1-1") == found.locate("阿見町中央1-1-1") == (36.03, 140.21)
    assert found.covers("茨城県つくば市")
    assert not found.covers("茨城県土浦市大和町9-1")


def test_stops_when_the_file_of_another_prefecture_was_given():
    with pytest.raises(ValueError, match="対象の地域の行がない"):
        points(lot("つくば市", "研究学園一丁目", "1", 36.08, 140.07))
