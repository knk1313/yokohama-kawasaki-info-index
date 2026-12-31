from pathlib import Path

from info_pipeline.area import AREAS, Area


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _row(slug: str, name: str, code: str, order: int) -> str:
    return f"  ({_text(slug)}, {_text(name)}, {_text(code[:2])}, {_text(code)}, {order})"


def seed_sql(area: Area) -> str:
    table = f"{area.schema_name}.cities"
    cities = [_row(city.slug, city.name, city.code, i * 100) for i, city in enumerate(area.cities, 1)]
    wards = [
        _row(ward.slug, city.name + ward.name, ward.code, i * 100 + j)
        for i, city in enumerate(area.cities, 1)
        for j, ward in enumerate(city.wards, 1)
    ]
    parents = [
        f"\nupdate {table} set parent_id = (select id from {table} where slug = {_text(city.slug)})\n"
        f"where slug in ({', '.join(_text(ward.slug) for ward in city.wards)});\n"
        for city in area.cities
        if city.wards
    ]
    rows = ",\n".join([*cities, *wards])
    return (
        f"insert into {table} (slug, name, pref_code, city_code, sort_order) values\n{rows}\n"
        "on conflict (slug) do update set name = excluded.name, sort_order = excluded.sort_order;\n" + "".join(parents)
    )


def seed_path(area: Area) -> Path:
    return AREAS / area.id / "seed.sql"
