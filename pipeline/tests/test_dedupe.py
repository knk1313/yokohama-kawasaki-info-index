import pytest

from info_pipeline.dedupe import (
    is_duplicate_candidate,
    is_part_of,
    match_venue,
    name_similarity,
    normalize_address,
    normalize_name,
    place_duplicate,
)


def test_normalization_ignores_width_spaces_and_which_ke_is_used():
    assert normalize_name("横浜市立　図書館") == normalize_name("横浜市立図書館")
    assert normalize_name("ＡＢＣホール") == "abcホール"
    assert normalize_name("屏風ヶ浦地域ケアプラザ") == normalize_name("屏風ケ浦地域ケアプラザ")


def test_bracketed_parts_are_kept_because_they_name_different_facilities():
    assert not is_duplicate_candidate("三ツ沢公園（球技場）", "三ツ沢公園（テニスコート）")
    assert is_duplicate_candidate("中央図書館（野毛山公園となり）", "中央図書館")


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("横浜市中央図書館", "横浜市 中央図書館", True),
        ("川崎市立中原図書館", "中原図書館", True),
        ("一中地区センター", "二宮会館", False),
        ("市民会館", "博物館", False),
    ],
)
def test_flags_names_that_are_similar_enough_to_check(a, b, expected):
    assert is_duplicate_candidate(a, b) is expected


def test_empty_names_are_never_similar():
    assert name_similarity("　・　", "、。") == 0.0


def test_a_short_name_contained_in_a_longer_one_counts_only_from_four_characters():
    assert name_similarity("川崎市立中原図書館", "中原図書館") == 0.8
    assert name_similarity("市民ホール", "ホール") < 0.6


PLACES = [
    ("p1", "中原市民館"),
    ("p2", "横浜市中央図書館"),
    ("p3", "等々力緑地"),
    ("p4", "等々力緑地"),
    ("p5", "文化会館"),
]


def test_links_a_venue_that_contains_a_place_name_of_four_or_more_characters():
    assert match_venue("パークシティ武蔵小杉ミッドスカイタワー1階・2階 中原市民館", PLACES) == "p1"


def test_prefers_the_longest_contained_place_name():
    assert match_venue("横浜市中央図書館 2階", PLACES + [("p6", "中央図書館")]) == "p2"


def test_does_not_link_when_two_different_places_match_equally():
    assert match_venue("等々力緑地催し物広場", PLACES) is None


def test_ignores_short_names_that_would_match_by_chance():
    assert match_venue("市民会館", [("p7", "会館")]) is None


def test_does_not_link_without_a_venue():
    assert match_venue(None, PLACES) is None


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("神奈川県横浜市保土ケ谷区川辺町2丁目9番地", "神奈川県横浜市保土ヶ谷区川辺町二丁目9番地"),
        ("神奈川県川崎市麻生区岡上5-1", "神奈川県川崎市麻生区大字岡上5番地1"),
        ("神奈川県横浜市中区本町６丁目５０番地１０", "横浜市中区本町六丁目50-10"),
        ("神奈川県川崎市川崎区宮本町２９７番５", "神奈川県川崎市川崎区宮本町297-5"),
    ],
)
def test_addresses_written_differently_normalize_to_the_same_text(a, b):
    assert normalize_address(a) == normalize_address(b)


def test_different_addresses_stay_different_and_so_does_the_same_town_in_another_ward():
    assert normalize_address("神奈川県横浜市中区本町1-1") != normalize_address("神奈川県横浜市中区本町1-2")
    assert normalize_address("神奈川県横浜市中区本町1-1") != normalize_address("神奈川県川崎市川崎区本町1-1")


@pytest.mark.parametrize(
    ("whole", "part"),
    [
        ("岸根公園", "岸根公園野球場"),
        ("富士見公園", "富士見公園テニスコート"),
        ("保土ケ谷公園", "保土ケ谷公園 野球場"),
        ("新横浜公園", "新横浜公園 ソフトボール場"),
        ("大師公園", "大師公園 野球場・多目的広場"),
    ],
)
def test_a_facility_inside_a_park_is_part_of_it_not_a_duplicate(whole, part):
    assert is_part_of(whole, part)
    assert is_part_of(part, whole)


def test_a_longer_name_that_is_not_a_facility_type_is_not_treated_as_a_part():
    assert not is_part_of("中央公園", "都筑中央公園")
    assert not is_part_of("岸根公園", "岸根公園")
    assert not is_part_of("大師公園", "大師公園 野球場・西館")


def test_places_with_locations_are_duplicates_only_when_close():
    assert place_duplicate("日本民家園", "川崎市立日本民家園", distance=28, addresses=(None, None))
    assert not place_duplicate("宮前市民館", "宮前市民館　菅生分館", distance=4290, addresses=(None, None))


def test_places_without_a_location_are_duplicates_when_names_match_and_addresses_are_the_same():
    same = ("神奈川県川崎市中原区等々力1番地1", "川崎市中原区等々力1-1")
    assert place_duplicate("等々力緑地", "等々力緑地", distance=None, addresses=same)
    assert not place_duplicate(
        "中央公園",
        "都筑中央公園",
        distance=None,
        addresses=("横浜市都筑区茅ケ崎中央57", "横浜市都筑区早渕2丁目"),
    )


def test_places_without_a_location_and_without_an_address_are_never_flagged_on_the_name_alone():
    assert not place_duplicate("等々力緑地", "等々力緑地", distance=None, addresses=(None, "川崎市中原区等々力"))


def test_a_facility_inside_a_park_at_the_same_address_is_not_a_duplicate():
    same = ("神奈川県横浜市港北区岸根町725", "神奈川県横浜市港北区岸根町725")
    assert not place_duplicate("岸根公園", "岸根公園野球場", distance=None, addresses=same)


def test_an_event_held_at_several_numbered_venues_is_linked_to_none_of_them():
    places = [("1", "みどりのプール"), ("2", "中原区役所")]
    assert match_venue("(1)高津市民館 (2)みどりのプール (3)中原区役所", places) is None
    assert match_venue("①高津市民館②みどりのプール", places) is None
    assert match_venue("⑴高津市民館 ⑵みどりのプール", places) is None
    assert match_venue("( 1 )高津市民館 ( 2 )みどりのプール", places) is None
    assert match_venue("みどりのプール(2階)", places) == "1"
    assert match_venue("みどりのプール 会議室(2)", places) == "1"


def test_an_event_that_lists_two_registered_places_is_linked_to_neither():
    places = [("1", "多摩市民館"), ("2", "生田緑地")]
    assert match_venue("多摩市民館（式典）、生田緑地（消防演技）", places) is None


def test_an_event_that_lists_one_registered_place_among_others_is_linked_to_it():
    places = [("1", "多摩市民館"), ("2", "生田緑地")]
    assert match_venue("駅前広場、多摩市民館", places) == "1"
    assert match_venue("多摩市民館大ホール（2階）、多摩市民館 大会議室（3階）", places) == "1"
    assert match_venue("多摩市民館（大ホール、会議室）", places) == "1"


def test_a_place_registered_with_its_city_is_found_by_the_short_name_events_use():
    places = [("1", "川崎市立中原図書館"), ("2", "川崎市立高津図書館"), ("3", "横浜市中央図書館")]
    assert match_venue("中原図書館 7階 多目的室", places) == "1"
    assert match_venue("川崎市立高津図書館 3階", places) == "2"
    assert match_venue("横浜市 中央図書館 集会室", places) == "3"


@pytest.mark.parametrize("venue", ["川崎市立中央図書館", "鶴見中央図書館", "北中央図書館"])
def test_a_short_name_inside_the_name_of_another_place_is_not_linked(venue):
    assert match_venue(venue, [("1", "横浜市立中央図書館")]) is None


def test_a_name_too_short_without_its_city_is_only_found_in_full():
    places = [("1", "横浜市立図書館")]
    assert match_venue("図書館", places) is None
    assert match_venue("横浜市立図書館 研修室", places) == "1"


@pytest.mark.parametrize(
    ("name", "venues"),
    [
        (
            "スポーツ・文化総合センター（カルッツかわさき）",
            [
                "カルッツかわさき",
                "カルッツかわさき　アクトスタジオ",
                "カルッツかわさき（川崎市スポーツ・文化総合センター）",
                "川崎市スポーツ・文化総合センター",
                "カルッツ かわさき3階",
            ],
        ),
        ("川崎市総合福祉センター（エポックなかはら）", ["エポックなかはら", "総合福祉センター 大会議室"]),
        (
            "男女共同参画センター（すくらむ２１）",
            ["川崎市男女共同参画センター　すくらむ21 ホール", "すくらむ21", "すくらむ２１ 第1研修室"],
        ),
        ("有馬・野川生涯学習支援施設（アリーノ）", ["アリーノ", "有馬・野川生涯学習支援施設 2階"]),
        ("野毛山荘（老人福祉センター）", ["野毛山荘", "野毛山荘(老人福祉センター)"]),
    ],
)
def test_an_event_finds_a_place_by_its_name_and_by_the_other_name_in_its_brackets(name, venues):
    for venue in venues:
        assert match_venue(venue, [("1", name), ("2", "別の施設")]) == "1", venue


@pytest.mark.parametrize(
    ("venue", "name"),
    [
        ("老人福祉センターうらしま荘", "野毛山荘（老人福祉センター）"),
        ("老人福祉センター", "野毛山荘（老人福祉センター）"),
        ("ログハウス公園", "国際交流研修センター（ログハウス）"),
        ("川島町公園こどもログハウス", "国際交流研修センター（ログハウス）"),
        ("新アリーノ通り商店街", "有馬・野川生涯学習支援施設（アリーノ）"),
        ("アリーノ通り商店街", "有馬・野川生涯学習支援施設（アリーノ）"),
    ],
)
def test_the_name_in_brackets_is_not_used_when_it_is_a_kind_of_place_or_only_a_piece_of_another_name(venue, name):
    assert match_venue(venue, [("1", name)]) is None


def test_an_event_in_a_park_is_not_linked_to_one_court_of_it_but_an_event_at_that_court_is():
    courts = [("1", "三ツ沢公園（テニスコート）")]
    assert match_venue("三ツ沢公園", courts) is None
    assert match_venue("岸根公園 テニスコート", courts) is None
    assert match_venue("三ツ沢公園（テニスコート）", courts) == "1"
    assert match_venue("三ツ沢公園テニスコート 1番", courts) == "1"


@pytest.mark.parametrize(
    ("venue", "name"),
    [
        ("東海大学 中央図書館", "横浜市立中央図書館"),
        ("川崎市 中央図書館", "横浜市立中央図書館"),
        ("川崎市民文化センター", "横浜市民文化センター"),
        ("児童公園", "本町児童公園"),
    ],
)
def test_a_short_name_is_only_trusted_at_the_start_or_right_after_its_own_city(venue, name):
    assert match_venue(venue, [("1", name)]) is None


@pytest.mark.parametrize(
    ("venue", "name"),
    [
        ("平和館 屋内広場 2階", "川崎市平和館 屋内広場"),
        ("総合自治会館", "川崎市総合自治会館"),
        ("川崎市 総合自治会館", "川崎市総合自治会館"),
        ("市民プラザ", "川崎市民プラザ（指定都市記念市民プラザ）"),
        ("市役所本庁舎 2階ホール", "川崎市役所本庁舎"),
        ("市民ギャラリー 展示室", "横浜市民ギャラリー"),
        ("屏風ヶ浦地域ケアプラザ", "横浜市屏風ケ浦地域ケアプラザ"),
    ],
)
def test_a_venue_written_without_the_city_or_the_brackets_is_found(venue, name):
    assert match_venue(venue, [("1", name)]) == "1"
