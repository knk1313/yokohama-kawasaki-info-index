import pytest
from pydantic import ValidationError

from info_pipeline import area
from info_pipeline.area import DEFAULT_AREA, Area, area_ids, current_area, load_area, module_name
from tests.other_areas import FLAT_FACTS, save


@pytest.mark.parametrize("area_id", area_ids())
def test_the_settings_of_every_area_can_be_read(area_id):
    assert load_area(area_id).id == area_id


@pytest.mark.parametrize("value", [None, "", " "])
def test_works_as_the_first_area_unless_one_is_named_since_workflows_pass_missing_inputs_as_empty_strings(
    monkeypatch, value
):
    monkeypatch.delenv("AREA", raising=False)
    if value is not None:
        monkeypatch.setenv("AREA", value)
    assert current_area().id == DEFAULT_AREA == "yokohama-kawasaki"


def test_works_as_the_area_named_in_the_environment(monkeypatch, tmp_path):
    save("lakeside-test", FLAT_FACTS, tmp_path)
    monkeypatch.setattr(area, "AREAS", tmp_path)
    monkeypatch.setenv("AREA", "lakeside-test")
    assert current_area().prefecture == "茨城県"


@pytest.mark.parametrize("named", ["atlantis", "../yokohama-kawasaki", "Yokohama-Kawasaki"])
def test_stops_on_an_area_that_does_not_exist_instead_of_falling_back_to_another_one(monkeypatch, named):
    monkeypatch.setenv("AREA", named)
    with pytest.raises(SystemExit, match="yokohama-kawasaki"):
        current_area()


def test_two_places_of_an_area_cannot_share_a_slug():
    twice = FLAT_FACTS | {"cities": [FLAT_FACTS["cities"][0], FLAT_FACTS["cities"][0]]}
    with pytest.raises(ValidationError, match="share a slug"):
        Area.model_validate({"id": "twice", **twice})


def test_the_list_of_sources_of_an_area_is_named_with_underscores_since_python_modules_have_no_hyphens():
    assert module_name("yokohama-kawasaki") == "yokohama_kawasaki"


def test_every_area_has_a_schema_of_its_own_since_two_in_one_would_show_each_others_places():
    schemas = [load_area(area_id).schema_name for area_id in area_ids()]
    assert len(set(schemas)) == len(schemas)


@pytest.mark.parametrize("schema", ["public", "auth", "storage", "supabase_migrations", "lakeside_private"])
def test_only_the_first_area_uses_the_public_schema_and_none_uses_one_of_supabase(schema):
    with pytest.raises(ValidationError, match="schema"):
        Area.model_validate({"id": "lakeside", **FLAT_FACTS, "schema": schema})
