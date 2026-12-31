from pathlib import Path

import pytest

from info_pipeline import area_seed, cli
from info_pipeline.area import area_ids, load_area
from info_pipeline.area_seed import seed_path, seed_sql
from tests.other_areas import FLAT, FLAT_FACTS, save

CONFIG = (Path(__file__).parents[2] / "supabase" / "config.jsonc").read_text(encoding="utf-8")


@pytest.mark.parametrize("area_id", area_ids())
def test_the_saved_seed_of_every_area_is_the_one_made_from_its_settings(area_id):
    area = load_area(area_id)
    assert seed_path(area).read_text(encoding="utf-8") == seed_sql(area), f"AREA={area_id} pipeline area-seed --write"


@pytest.mark.parametrize("area_id", area_ids())
def test_supabase_seeds_only_the_areas_of_the_public_schema_since_the_others_have_no_tables_when_it_runs(area_id):
    listed = f'"../areas/{area_id}/seed.sql"' in CONFIG
    assert listed == (load_area(area_id).schema_name == "public")


def test_lists_the_cities_by_hundreds_and_the_wards_of_each_right_after_it():
    sql = seed_sql(load_area("yokohama-kawasaki"))
    for row in (
        "('yokohama', '横浜市', '14', '14100', 100)",
        "('yokohama-tsurumi', '横浜市鶴見区', '14', '14101', 101)",
        "('yokohama-tsuzuki', '横浜市都筑区', '14', '14118', 118)",
        "('kawasaki', '川崎市', '14', '14130', 200)",
        "('kawasaki-asao', '川崎市麻生区', '14', '14137', 207)",
    ):
        assert row in sql


def test_an_area_without_wards_seeds_only_its_cities_in_its_own_schema_and_leaves_no_parent_to_set():
    assert seed_sql(FLAT) == (
        "insert into lakeside.cities (slug, name, pref_code, city_code, sort_order) values\n"
        "  ('tsukuba', 'つくば市', '08', '08220', 100),\n"
        "  ('tsukubamirai', 'つくばみらい市', '08', '08235', 200),\n"
        "  ('ryugasaki', '龍ヶ崎市', '08', '08208', 300),\n"
        "  ('ami', '阿見町', '08', '08443', 400),\n"
        "  ('miho', '美浦村', '08', '08442', 500)\n"
        "on conflict (slug) do update set name = excluded.name, sort_order = excluded.sort_order;\n"
    )


def test_a_quote_in_a_name_cannot_end_the_text_early():
    first = FLAT.cities[0].model_copy(update={"name": "O'Hara市"})
    assert "'O''Hara市'" in seed_sql(FLAT.model_copy(update={"cities": (first,)}))


def test_the_command_prints_the_seed_without_a_database_a_key_or_a_list_of_sources(monkeypatch, capsys):
    for name in ("DATABASE_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli, "current_area", lambda: FLAT)
    assert cli.main(["area-seed"]) == 0
    assert capsys.readouterr().out == seed_sql(FLAT)


def test_the_command_writes_the_seed_beside_the_settings_only_when_asked_to(monkeypatch, tmp_path):
    save("lakeside", FLAT_FACTS, tmp_path)
    monkeypatch.setattr(cli, "current_area", lambda: FLAT)
    monkeypatch.setattr(area_seed, "AREAS", tmp_path)
    cli.main(["area-seed"])
    assert not (tmp_path / "lakeside" / "seed.sql").exists()
    cli.main(["area-seed", "--write"])
    assert (tmp_path / "lakeside" / "seed.sql").read_text(encoding="utf-8") == seed_sql(FLAT)
