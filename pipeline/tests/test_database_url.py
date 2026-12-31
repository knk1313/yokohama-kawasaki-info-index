import re
import subprocess
import sys
from pathlib import Path

import pytest
from psycopg.conninfo import conninfo_to_dict

from info_pipeline import database_url
from info_pipeline.database_url import with_encoded_password

ROOT = Path(__file__).parents[2]
WORKFLOW = (ROOT / ".github" / "workflows" / "database.yml").read_text(encoding="utf-8")
HOST = "aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres"


def address(password: str) -> str:
    return f"postgresql://postgres.ref:{password}@{HOST}"


def run_as_the_workflow_does(value: str, tmp_path: Path) -> tuple[subprocess.CompletedProcess, str]:
    handed_on = tmp_path / "github_env"
    done = subprocess.run(
        [sys.executable, database_url.__file__],
        env={"DATABASE_URL": value, "GITHUB_ENV": str(handed_on)},
        capture_output=True,
        text=True,
    )
    return done, handed_on.read_text(encoding="utf-8") if handed_on.exists() else ""


@pytest.mark.parametrize("password", ["a#b", "a/b?c", "a%b", "a@b:c", "a b", "[a]", "a#b%41", "あ"])
def test_a_password_with_symbols_reaches_the_database_as_it_was_typed(password):
    assert conninfo_to_dict(with_encoded_password(address(password)))["password"] == password


@pytest.mark.parametrize("password", ["abc123", "a%23b", "a!b$c&d*e"])
def test_an_address_that_already_works_is_left_as_it_is(password):
    assert with_encoded_password(address(password)) == address(password)


def test_drops_the_spaces_and_line_breaks_that_come_along_when_pasting():
    assert with_encoded_password(f"\n{address(' abc123\n')}\n") == address("abc123")


def test_an_address_without_a_password_is_left_as_it_is():
    assert with_encoded_password(f"postgresql://postgres.ref@{HOST}") == f"postgresql://postgres.ref@{HOST}"


def test_the_workflow_hands_the_encoded_address_to_the_steps_that_follow(tmp_path):
    done, handed_on = run_as_the_workflow_does(address("a#b"), tmp_path)
    assert done.returncode == 0
    assert handed_on == f"ENCODED_DATABASE_URL={address('a%23b')}\n"


def test_the_workflow_prints_the_password_only_in_commands_that_hide_it_from_the_log(tmp_path):
    done, _ = run_as_the_workflow_does(address("a%b#c"), tmp_path)
    assert done.stderr == ""
    assert done.stdout.splitlines() == [
        f"::add-mask::{address('a%2525b%2523c')}",
        "::add-mask::a%2525b%2523c",
        "::add-mask::a%25b#c",
    ]


def test_the_database_commands_use_the_encoded_address():
    commands = re.findall(r"run: (supabase db push .+)", WORKFLOW)
    assert len(commands) == 2
    assert all('--db-url "$ENCODED_DATABASE_URL"' in command for command in commands)
    assert WORKFLOW.index("python3 pipeline/src/info_pipeline/database_url.py") < WORKFLOW.index(commands[0])
