import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from info_pipeline.area import load_area

WORKFLOWS = Path(__file__).parents[2] / ".github" / "workflows"
WORKFLOW = (WORKFLOWS / "pipeline.yml").read_text(encoding="utf-8")
DATABASE = (WORKFLOWS / "database.yml").read_text(encoding="utf-8")
CHECK = (WORKFLOWS / "check-sources.yml").read_text(encoding="utf-8")


def step(name: str, workflow: str = WORKFLOW) -> str:
    return next(part for part in re.split(r"\n      - ", workflow) if part.startswith(f"name: {name}\n"))


def job(name: str, workflow: str = WORKFLOW) -> str:
    return re.split(r"\n(?=  \S)", workflow.split(f"\n  {name}:\n", 1)[1])[0]


def listed_areas(tmp_path: Path, area: str, daily: dict[str, bool]) -> list[str]:
    for area_id, imported in daily.items():
        folder = tmp_path / "areas" / area_id
        folder.mkdir(parents=True)
        (folder / "area.json").write_text(json.dumps({"dailyImport": imported}), encoding="utf-8")
    command = re.search(r"\n        run: \|\n((?: {10}.+\n)+)", step("List the areas to import"))
    assert command is not None
    output = tmp_path / "output"
    env = {"PATH": os.environ["PATH"], "AREA": area, "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-e", "-c", command[1]], cwd=tmp_path, env=env, check=True)
    said = output.read_text(encoding="utf-8")
    assert said.startswith("ids=") and said.count("\n") == 1
    return json.loads(said.removeprefix("ids="))


def arguments_of_the_one_source_step(tmp_path: Path, force: str, source: str = "kawasaki-events") -> list[str]:
    fake_uv = tmp_path / "uv"
    fake_uv.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    fake_uv.chmod(0o755)
    command = re.search(r"^ +run: (.+)$", step("Run one source"), re.MULTILINE)
    assert command is not None
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "SOURCE": source, "FORCE": force}
    done = subprocess.run(["bash", "-e", "-c", command[1]], env=env, capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def test_reads_unchanged_pages_again_when_a_manual_run_of_one_source_asks_for_it(tmp_path):
    assert arguments_of_the_one_source_step(tmp_path, force="true") == [
        "run",
        "pipeline",
        "run",
        "--source",
        "kawasaki-events",
        "--force",
    ]


@pytest.mark.parametrize("force", ["false", ""])
def test_skips_unchanged_pages_unless_the_manual_run_asks_for_them(tmp_path, force):
    assert "--force" not in arguments_of_the_one_source_step(tmp_path, force)


def test_passes_a_source_with_shell_characters_as_one_argument_so_it_cannot_run_a_command(tmp_path):
    assert arguments_of_the_one_source_step(tmp_path, force="true", source="a; echo b")[4] == "a; echo b"


def test_hands_the_checkbox_to_the_step_through_the_environment_and_leaves_it_off_by_default():
    assert "FORCE: ${{ inputs.force }}" in step("Run one source")
    checkbox = re.search(r"\n      force:\n((?: {8}.+\n)+)", WORKFLOW)
    assert checkbox is not None
    assert "type: boolean" in checkbox[1]
    assert "default: false" in checkbox[1]


def test_never_reads_every_source_again_at_once_since_the_checkbox_is_for_repairing_one_source():
    assert "force" not in step("Run all sources").lower()


def test_runs_every_registered_source_so_a_new_one_needs_no_change_here():
    command = re.search(r"^ +run: (.+)$", step("Run all sources"), re.MULTILINE)
    assert command is not None and command[1] == "uv run pipeline run --all"


@pytest.mark.parametrize(
    "name",
    [
        "Find duplicates in saved data",
        "Take ended events off the site",
        "Give events without a category one from their name",
        "Drop old records of reads that changed nothing",
    ],
)
def test_tidies_the_saved_data_also_on_a_day_when_a_source_could_not_be_read(name):
    condition = re.search(r"^ +if: (.+)$", step(name), re.MULTILINE)
    assert condition is not None and "!cancelled()" in condition[1]


def test_the_daily_run_stays_off_until_the_owner_turns_it_on():
    condition = re.search(r"^    if: (.+)$", job("areas"), re.MULTILINE)
    assert condition is not None
    assert condition[1] == "github.event_name == 'workflow_dispatch' || vars.PIPELINE_ENABLED == 'true'"
    assert "\n    needs: areas\n" in f"\n{job('run')}"


def test_passes_only_the_settings_that_the_pipeline_reads_and_leaves_the_address_of_the_site_to_the_area():
    settings = set(re.findall(r"^      ([A-Z_]+): \$\{\{ (?:secrets|vars|matrix)\.", WORKFLOW, re.MULTILINE))
    assert settings == {"AREA", "DATABASE_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"}
    assert "AREA: ${{ matrix.area }}" in job("run")


def test_the_daily_run_imports_every_area_that_asks_for_it_and_no_other(tmp_path):
    daily = {"lakeside": True, "new-town": False, "yokohama-kawasaki": True}
    assert listed_areas(tmp_path, area="", daily=daily) == ["lakeside", "yokohama-kawasaki"]


def test_the_daily_run_has_nothing_to_do_when_no_area_asks_for_it_since_an_empty_matrix_would_be_an_error(tmp_path):
    assert listed_areas(tmp_path, area="", daily={"new-town": False}) == []
    assert "\n    if: needs.areas.outputs.ids != '[]'\n" in job("run")


def test_yokohama_and_kawasaki_are_imported_every_day():
    assert load_area("yokohama-kawasaki").dailyImport is True


def test_a_manual_run_imports_only_the_area_it_names_even_one_that_is_not_imported_every_day(tmp_path):
    daily = {"new-town": False, "yokohama-kawasaki": True}
    assert listed_areas(tmp_path, area="new-town", daily=daily) == ["new-town"]


def test_an_area_with_shell_characters_or_a_line_break_stays_one_name_that_the_pipeline_then_refuses(tmp_path):
    named = 'a"; echo b\nids=["c"]'
    assert listed_areas(tmp_path, area=named, daily={"yokohama-kawasaki": True}) == [named]


def test_areas_are_imported_one_after_another_since_they_share_a_database_and_one_that_fails_does_not_stop_the_rest():
    assert "\n      max-parallel: 1\n" in job("run")
    assert "\n      fail-fast: false\n" in job("run")
    assert "\n        area: ${{ fromJSON(needs.areas.outputs.ids) }}\n" in job("run")
    assert "\nconcurrency:\n  group: pipeline\n  cancel-in-progress: false\n" in WORKFLOW


@pytest.mark.parametrize("workflow", [WORKFLOW, DATABASE, CHECK], ids=["pipeline", "database", "check-sources"])
def test_a_person_starts_a_run_for_the_first_area_unless_another_one_is_typed(workflow):
    form = re.search(r"\n  workflow_dispatch:\n    inputs:\n((?: {6}.+\n)+)", workflow)
    assert form is not None
    area = re.search(r"^      area:\n((?: {8}.+\n)+)", form[1], re.MULTILINE)
    assert area is not None
    assert "        default: yokohama-kawasaki\n" in area[1]


@pytest.mark.parametrize("workflow", [WORKFLOW, DATABASE, CHECK], ids=["pipeline", "database", "check-sources"])
def test_what_a_person_typed_reaches_the_shell_only_through_the_environment(workflow):
    commands = re.findall(r"\n +(?:- )?run: (\|\n(?: {10}.+\n)+|.+)", workflow)
    assert commands
    assert [command for command in commands if "${{" in command] == []


def test_the_database_workflow_hands_its_area_to_the_import_that_follows():
    assert "\n    with:\n      area: ${{ inputs.area }}\n" in job("import", DATABASE)
    asked = re.search(r"\n  workflow_call:\n    inputs:\n      area:\n((?: {8}.+\n)+)", WORKFLOW)
    assert asked is not None and "required: true" in asked[1]


def test_the_check_of_the_sources_reads_those_of_the_area_it_was_started_for():
    assert "AREA: ${{ inputs.area }}" in step("Read the sources without saving anything", CHECK)


def test_is_asked_for_right_after_midnight_in_japan_since_github_starts_it_three_to_seven_hours_late():
    crons = re.findall(r'^ +- cron: "(\d+) (\d+) \* \* \*"$', WORKFLOW, re.MULTILINE)
    assert len(crons) == 1
    minute, hour = (int(part) for part in crons[0])
    after_midnight = (hour * 60 + minute + 9 * 60) % (24 * 60)
    assert 60 <= after_midnight < 120
