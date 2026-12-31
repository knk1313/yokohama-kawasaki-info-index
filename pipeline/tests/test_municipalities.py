import pytest

from info_pipeline.municipalities import CITIES, HERE, WARDS, Municipalities, ward_in, ward_slug
from tests.other_areas import FLAT, MIXED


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


FLAT_PLACES = Municipalities(FLAT)


@pytest.mark.parametrize(
    ("address", "slug"),
    [
        ("つくば市研究学園1-1-1", "tsukuba"),
        ("茨城県つくば市研究学園1-1-1", "tsukuba"),
        ("〒305-8555 茨城県 つくば市研究学園1-1-1", "tsukuba"),
        ("〒305-8555 つくば市研究学園1-1-1", "tsukuba"),
        ("茨城県つくばみらい市福田195", "tsukubamirai"),
        ("つくば市立原1-1", "tsukuba"),
        ("茨城県稲敷郡阿見町中央1-1-1", "ami"),
        ("稲敷郡阿見町中央1-1-1", "ami"),
        ("茨城県阿見町中央1-1-1", "ami"),
        ("茨城県稲敷郡美浦村受領1515", "miho"),
        ("茨城県龍ケ崎市3710", "ryugasaki"),
        ("茨城県龍ヶ崎市3710", "ryugasaki"),
    ],
)
def test_in_an_area_without_wards_an_address_is_placed_by_its_city_town_or_village_with_or_without_the_county(
    address, slug
):
    assert FLAT_PLACES.ward_in(address) == slug
    assert FLAT_PLACES.area_of(address) == slug


@pytest.mark.parametrize(
    "address",
    [
        None,
        "",
        "茨城県",
        "つくば",
        "茨城県土浦市大和町9-1",
        "福島県阿見町1-1",
        "福島県稲敷郡阿見町1-1",
        "東京都西つくば市1-1",
        "オンライン",
    ],
)
def test_in_an_area_without_wards_a_place_of_the_same_name_elsewhere_is_not_taken_for_one_of_the_area(address):
    assert FLAT_PLACES.ward_in(address) is None
    assert FLAT_PLACES.area_of(address) is None


def test_in_an_area_without_wards_the_names_are_those_of_the_cities_as_they_are_written_officially():
    assert FLAT_PLACES.cities["ryugasaki"] == FLAT_PLACES.area_name("ryugasaki") == "龍ヶ崎市"
    assert FLAT_PLACES.wards["ami"] == {}
    assert FLAT_PLACES.ward_slug("ami", "中区") is None


def test_an_area_can_mix_cities_with_wards_and_cities_without():
    places = Municipalities(MIXED)
    assert places.ward_in("神奈川県横浜市中区本町1-1") == "yokohama-naka"
    assert places.ward_in("神奈川県逗子市逗子5-2-16") == "zushi"
    assert places.ward_in("神奈川県横浜市本町1-1") is None


def test_an_address_belongs_to_its_ward_and_to_the_city_it_starts_with_when_no_ward_is_written():
    assert HERE.area_of("神奈川県川崎市川崎区宮本町1") == "kawasaki-kawasaki"
    assert HERE.area_of("神奈川県川崎市宮本町1") == "kawasaki"
    assert HERE.area_of(" 神奈川県 横浜市") == "yokohama"
    assert HERE.area_of("相模原市横浜市場") is None
    assert HERE.area_of("東京都港区芝1-1") is None
