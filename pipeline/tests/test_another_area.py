import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import info_pipeline
from info_pipeline.area import area_ids, load_area
from tests.other_areas import FLAT_FACTS, save

PACKAGE = Path(info_pipeline.__file__).parent
SHARED = [path for path in PACKAGE.rglob("*.py") if path.parent.name not in ("adapters", "areas")] + [
    PACKAGE / "adapters" / "base.py",
    PACKAGE / "adapters" / "event_picks.py",
    PACKAGE / "adapters" / "open_data_set.py",
    PACKAGE / "adapters" / "standard_facilities.py",
    PACKAGE / "adapters" / "standard_hours.py",
]
ASK = """
import json, sys
from pathlib import Path
from datetime import datetime
from info_pipeline import area
area.AREAS = Path(sys.argv[1])
from info_pipeline import config, dedupe, records, texts
from info_pipeline.adapters.standard_facilities import area_of, position
from info_pipeline.storage import storage_path
print(json.dumps({
    "site": config.site_url(),
    "bot": config.user_agent(config.site_url()),
    "inside": records.in_region(36.08, 140.07),
    "yokohama inside": records.in_region(35.45, 139.64),
    "position": position("36.08", "140.07"),
    "address": texts.clean_address("茨城県つくば市研究学園1-1-1"),
    "addresses": [dedupe.normalize_address(f"{prefecture}つくば市天王台1-1") for prefecture in ("茨城県", "")],
    "area of": area_of("茨城県稲敷郡阿見町中央1-1-1"),
    "venue": dedupe.match_venue("中央図書館 2階", [("1", "龍ヶ崎市立中央図書館")]),
    "stored at": storage_path("tsukuba-events", datetime(2026, 12, 31), "abc", "text/html"),
}, ensure_ascii=False))
"""


@pytest.fixture(scope="module")
def answers(tmp_path_factory) -> dict:
    areas = tmp_path_factory.mktemp("areas")
    save("lakeside", FLAT_FACTS, areas)
    done = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", ASK, str(areas)], env={"AREA": "lakeside"}, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_bot_of_another_area_introduces_itself_with_the_id_and_the_address_of_that_area(answers):
    assert answers["site"] == "https://lakeside.example"
    assert answers["bot"] == "lakeside-bot/0.1 (+https://lakeside.example)"


def test_another_area_takes_only_positions_within_its_own_bounds(answers):
    assert answers["inside"] is True
    assert answers["yokohama inside"] is False
    assert answers["position"] == [36.08, 140.07]


def test_another_area_reads_addresses_with_its_own_prefecture_and_places(answers):
    assert answers["address"] == "つくば市研究学園1-1-1"
    assert answers["addresses"] == ["つくば市天王台1-1"] * 2
    assert answers["area of"] == "ami"


def test_another_area_finds_a_venue_whose_name_leaves_out_the_name_of_the_city(answers):
    assert answers["venue"] == "1"


def test_an_area_that_shares_the_database_keeps_its_raw_documents_in_a_folder_of_its_own(answers):
    assert answers["stored at"] == "lakeside/tsukuba-events/2026/12/31/abc.html"


@pytest.mark.parametrize("path", SHARED, ids=lambda path: str(path.relative_to(PACKAGE)))
def test_the_shared_code_names_no_area_so_that_adding_one_does_not_touch_it(path):
    code = path.read_text(encoding="utf-8")
    if path.name == "area.py":
        code = re.sub(r'^DEFAULT_AREA = ".+"$', "", code, flags=re.MULTILINE)
    areas = [load_area(area_id) for area_id in area_ids()]
    places = [place for area in areas for city in area.cities for place in (city, *city.wards)]
    names = {place.name for place in places} | {
        fact for area in areas for fact in (area.id, area.prefecture, area.name, area.url)
    }
    names |= {"北海道", "東京都", "京都府", "大阪府", "茨城県", "つくば市"}
    words = set(re.findall(r"[a-z]+(?:-[a-z]+)*", code))
    assert [name for name in names if name in code] == []
    assert words & {place.slug for place in places} == set()
