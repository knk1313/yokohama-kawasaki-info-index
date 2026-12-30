import pytest

from info_pipeline.municipalities import CITIES, WARDS, ward_in, ward_slug


@pytest.mark.parametrize(
    ("city", "ward", "slug"), [(city, ward, slug) for city, wards in WARDS.items() for ward, slug in wards.items()]
)
def test_every_ward_is_known_by_its_name_and_found_in_an_address(city, ward, slug):
    assert slug.startswith(f"{city}-")
    assert ward_slug(city, ward) == slug
    for address in (f"神奈川県{CITIES[city]}{ward}本町1-1", f"{CITIES[city]}{ward}", f"{CITIES[city]} {ward} 本町１"):
        assert ward_in(address) == slug


def test_yokohama_has_18_wards_and_kawasaki_7_and_no_two_share_a_slug():
    assert {city: len(wards) for city, wards in WARDS.items()} == {"yokohama": 18, "kawasaki": 7}
    assert len({slug for wards in WARDS.values() for slug in wards.values()}) == 25


def test_the_city_named_like_one_of_its_wards_is_not_taken_for_that_ward():
    assert ward_in("川崎市川崎区宮本町1") == "kawasaki-kawasaki"
    assert ward_in("川崎市宮本町1") is None
    assert ward_in("神奈川県横浜市神奈川区広台太田町3-8") == "yokohama-kanagawa"


@pytest.mark.parametrize("name", ["保土ケ谷区", "保土ヶ谷区", "保土ｹ谷区"])
def test_hodogaya_is_found_whichever_ke_it_is_written_with(name):
    assert ward_slug("yokohama", name) == "yokohama-hodogaya"
    assert ward_in(f"横浜市{name}川辺町2-9") == "yokohama-hodogaya"


@pytest.mark.parametrize(
    "address",
    [
        None,
        "",
        "横浜市",
        "神奈川県川崎市",
        "中区本町1-1",
        "東京都大田区蒲田5-13-14",
        "東京都港区芝1-1",
        "神奈川県相模原市中央区中央2-11-15",
        "神奈川県鎌倉市御成町18-10",
        "横浜市役所",
        "川崎市市民ミュージアム",
        "オンライン",
    ],
)
def test_an_address_without_one_of_the_wards_has_none_even_when_it_names_a_ward_of_another_city(address):
    assert ward_in(address) is None


def test_a_ward_of_the_other_city_is_not_a_ward_of_this_one():
    assert ward_slug("kawasaki", "中区") is None
    assert ward_slug("yokohama", "中原区") is None
    assert ward_slug("yokohama", None) is None
