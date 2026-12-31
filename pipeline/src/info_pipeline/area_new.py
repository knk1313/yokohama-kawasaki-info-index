import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from info_pipeline.area import AREAS, Area, module_name
from info_pipeline.area_seed import seed_sql

COLUMNS = 5
SOURCES = """from info_pipeline.adapters.base import Adapter

ADAPTERS: tuple[Adapter, ...] = ()
"""


def _place(text: str) -> tuple[str, str, str]:
    slug, _, rest = text.partition("=")
    name, _, code = rest.partition(":")
    if not (slug and name and code):
        raise SystemExit(f"「{text}」は、ID=名前:市区町村コード の形で書いてください（例: hibari=ひばり市:99201）")
    return slug, name, code


def _cities(cities: Sequence[str], wards: Sequence[str]) -> list[dict[str, Any]]:
    left = [_place(ward) for ward in wards]
    found = []
    for i, (slug, name, code) in enumerate(map(_place, cities)):
        own = [ward for ward in left if ward[0].startswith(f"{slug}-")]
        left = [ward for ward in left if ward not in own]
        places = [
            {"slug": ward, "name": label, "code": number, "tile": _tile(j)}
            for j, (ward, label, number) in enumerate(own)
        ]
        found.append({"slug": slug, "name": name, "code": code, **({"wards": places} if own else {"tile": _tile(i)})})
    if left:
        raise SystemExit(f"どの市のものか分からない区があります: {left[0][0]}（区のIDは「市のID-」で始めてください）")
    return found


def _tile(index: int) -> dict[str, int]:
    return {"row": index // COLUMNS + 1, "col": index % COLUMNS + 1}


def _bounds(text: str) -> dict[str, float]:
    parts = text.split(",")
    try:
        south, north, west, east = (float(part) for part in parts)
    except ValueError:
        raise SystemExit("--bounds は「南の緯度,北の緯度,西の経度,東の経度」の形で書いてください") from None
    if not (20 < south < north < 46 and 122 < west < east < 154):
        raise SystemExit("--bounds が日本の範囲にないか、順番が違います（南,北,西,東の順）")
    return {"south": south, "north": north, "west": west, "east": east}


def _covered(names: Sequence[str]) -> str:
    return "と".join(names) if len(names) <= 2 else f"{names[0]}と周辺の市町村"


def area_facts(
    area_id: str, around: str, prefecture: str, bounds: str, cities: Sequence[str], wards: Sequence[str]
) -> dict[str, Any]:
    places = _cities(cities, wards)
    region = "区" if all(city.get("wards") for city in places) else "市町村"
    covered = _covered([city["name"] for city in places])
    return {
        "name": f"{around}について",
        "url": f"https://{area_id}-info-index.vercel.app",
        "prefecture": prefecture,
        "schema": module_name(area_id),
        "dailyImport": False,
        "bounds": _bounds(bounds),
        "words": {
            "around": around,
            "covered": covered,
            "region": region,
            "homeHeading": [f"{around}の", "イベント・", "公共施設・", "公園を探す"],
            "description": f"{covered}のイベント、図書館や体育館などの公共施設、公園を、{region}ごとに、"
            "出典と最終確認日時つきで探せます。",
            "regionGroupsNote": f"{region}ごとに、イベント、公共施設、公園をまとめています。",
            "noEventsNote": f"0件の{region}の催しは、まだ集めていません。",
            "facilityKinds": "図書館、公民館、体育館、文化施設",
            "facilityExamples": "図書館や公民館などの公共施設",
            "shareImage": [f"{covered}の", "イベント・公共施設・公園"],
        },
        "filters": {
            "facility": {"amenities": ["parking"], "fee": False},
            "spot": {"amenities": ["playground", "parking"], "fee": False},
        },
        "eventSteps": [1, 10, 20, 50],
        "tileColumns": COLUMNS,
        "cities": places,
    }


def _written(value: Any, indent: int = 0) -> str:
    pad, inner = "  " * indent, "  " * (indent + 1)
    flat = json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        short = f"{{ {flat[1:-1]} }}"
        if indent and len(short) <= 110 and '"amenities"' not in flat and "[" not in flat:
            return short
        lines = [
            f"{inner}{json.dumps(key, ensure_ascii=False)}: {_written(item, indent + 1)}" for key, item in value.items()
        ]
        return "{\n" + ",\n".join(lines) + f"\n{pad}}}"
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return "[\n" + ",\n".join(f"{inner}{_written(item, indent + 1)}" for item in value) + f"\n{pad}]"
    return flat


def create_area(area_id: str, facts: dict[str, Any], areas: Path = AREAS, sources: Path | None = None) -> list[Path]:
    area = Area.model_validate({"id": area_id, **facts})
    folder = areas / area_id
    module = (sources or Path(__file__).parent / "areas") / f"{module_name(area_id)}.py"
    if folder.exists() or module.exists():
        raise SystemExit(f"{area_id} はもうあります")
    folder.mkdir(parents=True)
    written = {
        folder / "area.json": _written(facts) + "\n",
        folder / "seed.sql": seed_sql(area),
        module: SOURCES,
    }
    for path, text in written.items():
        path.write_text(text, encoding="utf-8")
    return list(written)
