import os
import re
import subprocess
from pathlib import Path

import pytest

WORKFLOW = (Path(__file__).parents[2] / ".github" / "workflows" / "pipeline.yml").read_text(encoding="utf-8")


def step(name: str) -> str:
    return next(part for part in re.split(r"\n      - ", WORKFLOW) if part.startswith(f"name: {name}\n"))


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
    condition = re.search(r"^    if: (.+)$", WORKFLOW, re.MULTILINE)
    assert condition is not None
    assert condition[1] == "github.event_name == 'workflow_dispatch' || vars.PIPELINE_ENABLED == 'true'"


def test_passes_only_the_settings_that_the_pipeline_reads():
    settings = set(re.findall(r"^      ([A-Z_]+): \$\{\{ (?:secrets|vars)\.", WORKFLOW, re.MULTILINE))
    assert settings == {"DATABASE_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SITE_URL"}


def test_is_asked_for_right_after_midnight_in_japan_since_github_starts_it_three_to_seven_hours_late():
    crons = re.findall(r'^ +- cron: "(\d+) (\d+) \* \* \*"$', WORKFLOW, re.MULTILINE)
    assert len(crons) == 1
    minute, hour = (int(part) for part in crons[0])
    after_midnight = (hour * 60 + minute + 9 * 60) % (24 * 60)
    assert 60 <= after_midnight < 120
