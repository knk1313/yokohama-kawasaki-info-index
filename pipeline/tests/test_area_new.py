import json

import pytest

from info_pipeline.area import AREAS, Area
from info_pipeline.area_new import _written, area_facts, create_area
from info_pipeline.area_seed import seed_sql

TOWNS = ["hibari=ひばり市:99201", "misaki=みさき町:99301", "minami=みなみ村:99302"]
BOUNDS = "35.0,36.0,139.0,140.0"


def facts(cities=TOWNS, wards=(), bounds=BOUNDS, area_id="aozora"):
    return area_facts(area_id, "ひばり周辺", "青空県", bounds, cities, wards)


def test_one_command_gives_a_whole_area_that_the_pipeline_and_the_web_accept(tmp_path):
    made = create_area("aozora", facts(), tmp_path / "areas", tmp_path)
    assert [path.name for path in made] == ["area.json", "seed.sql", "aozora.py"]
    area = Area.model_validate({"id": "aozora", **json.loads(made[0].read_text(encoding="utf-8"))})
    assert (area.name, area.schema_name) == ("ひばり周辺について", "aozora")
    assert made[1].read_text(encoding="utf-8") == seed_sql(area)


def test_a_new_area_is_not_imported_every_day_until_someone_turns_it_on_and_never_lands_in_the_first_schema():
    made = facts(area_id="aozora-east")
    assert made["dailyImport"] is False
    assert made["schema"] == "aozora_east"


def test_wards_go_under_the_city_whose_id_they_start_with_and_get_a_place_on_the_map():
    made = facts(["minato=みなと市:99100"], ["minato-chuo=中央区:99101", "minato-higashi=東区:99102"])
    assert [ward["slug"] for ward in made["cities"][0]["wards"]] == ["minato-chuo", "minato-higashi"]
    assert "tile" not in made["cities"][0]
    assert (made["words"]["region"], made["words"]["covered"]) == ("区", "みなと市")


def test_the_tiles_fill_the_rows_in_order_so_that_none_overlap_before_someone_arranges_them():
    made = facts([f"c{n}=市{n}:{99000 + n}" for n in range(7)])
    assert [(city["tile"]["row"], city["tile"]["col"]) for city in made["cities"]][4:] == [(1, 5), (2, 1), (2, 2)]


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"cities": ["hibari"]}, "ID=名前"),
        ({"wards": ["minato-chuo=中央区:99101"]}, "minato-chuo"),
        ({"bounds": "139.0,140.0,35.0,36.0"}, "順"),
        ({"bounds": "35"}, "--bounds"),
    ],
)
def test_a_wrong_argument_stops_with_what_to_write_instead(changes, said):
    with pytest.raises(SystemExit, match=said):
        facts(**changes)


def test_never_writes_over_an_area_that_exists(tmp_path):
    create_area("aozora", facts(), tmp_path / "areas", tmp_path)
    with pytest.raises(SystemExit, match="もうあります"):
        create_area("aozora", facts(), tmp_path / "areas", tmp_path)


def test_writes_the_settings_in_the_same_form_as_the_first_area_so_a_change_shows_as_few_lines():
    text = (AREAS / "yokohama-kawasaki" / "area.json").read_text(encoding="utf-8")
    assert json.loads(_written(json.loads(text))) == json.loads(text)
    assert max(len(line) for line in _written(facts()).splitlines()) < 160
