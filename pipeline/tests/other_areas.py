import json
from pathlib import Path

from info_pipeline.area import AREAS, DEFAULT_AREA, Area

FACTS = json.loads((AREAS / DEFAULT_AREA / "area.json").read_text(encoding="utf-8"))


def _flat(slug: str, name: str, code: str, col: int) -> dict:
    return {"slug": slug, "name": name, "code": code, "tile": {"row": 1, "col": col}}


FLAT_FACTS = FACTS | {
    "name": "湖のまわりについて",
    "url": "https://lakeside.example",
    "prefecture": "茨城県",
    "schema": "lakeside",
    "dailyImport": False,
    "bounds": {"south": 35.9, "north": 36.3, "west": 139.9, "east": 140.4},
    "cities": [
        _flat("tsukuba", "つくば市", "08220", 1),
        _flat("tsukubamirai", "つくばみらい市", "08235", 2),
        _flat("ryugasaki", "龍ヶ崎市", "08208", 3),
        _flat("ami", "阿見町", "08443", 4),
        _flat("miho", "美浦村", "08442", 5),
    ],
}
FLAT = Area.model_validate({"id": "lakeside", **FLAT_FACTS})
MIXED = Area.model_validate(
    {"id": "mixed", **FACTS, "cities": [*FACTS["cities"], _flat("zushi", "逗子市", "14208", 1)]}
)


def save(area_id: str, facts: dict, areas: Path) -> None:
    (areas / area_id).mkdir(parents=True)
    (areas / area_id / "area.json").write_text(json.dumps(facts, ensure_ascii=False), encoding="utf-8")
