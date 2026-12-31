import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from info_pipeline import areas
from info_pipeline.area import area_ids, module_name
from info_pipeline.registry import ADAPTERS, adapters_of, by_slug


@dataclass(frozen=True)
class NamedAdapter:
    spec: SimpleNamespace


def named(slug: str) -> NamedAdapter:
    return NamedAdapter(SimpleNamespace(slug=slug))


def test_every_area_has_a_list_of_sources_and_every_list_belongs_to_an_area():
    lists = {path.stem for path in Path(areas.__file__).parent.glob("*.py")} - {"__init__"}
    assert lists == {module_name(area_id) for area_id in area_ids()}


@pytest.mark.parametrize("area_id", area_ids())
def test_every_area_can_load_its_sources(area_id):
    assert all(slug == adapter.spec.slug for slug, adapter in adapters_of(area_id).items())


def test_yokohama_and_kawasaki_read_the_sources_in_this_order_with_the_ones_checked_by_hand_last():
    assert list(ADAPTERS) == [
        "kanagawa-libraries",
        "kanagawa-parks",
        "kawasaki-facilities",
        "kawasaki-children",
        "yokohama-playrooms",
        "yokohama-hiroba",
        "yokohama-institutions",
        "kawasaki-events",
        "yokohama-events",
        "event-picks",
    ]


def test_an_area_without_a_list_of_sources_is_told_which_file_to_make():
    with pytest.raises(SystemExit, match=r"AREA=no-such-area .*info_pipeline/areas/no_such_area\.py"):
        adapters_of("no-such-area")


def test_a_list_that_fails_to_import_something_else_is_not_reported_as_missing(monkeypatch, tmp_path):
    (tmp_path / "broken_area.py").write_text("import no_such_library\n", encoding="utf-8")
    monkeypatch.setattr(areas, "__path__", [str(tmp_path)])
    with pytest.raises(ModuleNotFoundError, match="no_such_library"):
        adapters_of("broken-area")


def test_two_sources_with_one_id_stop_the_run_since_one_of_them_would_silently_never_be_read():
    with pytest.raises(SystemExit, match="twice"):
        by_slug([named("once"), named("twice"), named("twice")])


def test_an_unknown_area_stops_every_command_with_the_ids_that_exist():
    done = subprocess.run(
        [sys.executable, "-m", "info_pipeline.cli", "sources"], env={"AREA": "atlantis"}, capture_output=True, text=True
    )
    assert done.returncode == 1
    assert "AREA=atlantis" in done.stderr and "yokohama-kawasaki" in done.stderr
