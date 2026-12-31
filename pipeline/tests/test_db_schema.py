import re
from datetime import date
from pathlib import Path

import pytest

from info_pipeline import db
from info_pipeline.runner import Runner, scan_duplicates
from info_pipeline.storage import MemoryStore
from tests.local_db import connect_or_skip
from tests.test_runner_db import FakeAdapter, RolledBackRepository, library, spec

ELSEWHERE = "t_elsewhere"


def test_no_sql_names_the_schema_so_that_one_code_writes_to_the_tables_of_every_area():
    code = "\n".join(path.read_text(encoding="utf-8") for path in Path(db.__file__).parent.rglob("*.py"))
    assert re.findall(r"\b(?:public|private)\.\w+", code) == []


@pytest.mark.db
@pytest.mark.parametrize(("schema", "path"), [(None, "public, extensions"), (ELSEWHERE, f"{ELSEWHERE}, extensions")])
def test_works_in_the_schema_of_the_area_and_stays_there_after_a_rollback(schema, path):
    with connect_or_skip(schema) as conn:
        assert conn.execute("show search_path").fetchone() == {"search_path": path}
        conn.rollback()
        assert conn.execute("show search_path").fetchone() == {"search_path": path}


@pytest.mark.db
def test_opens_no_transaction_of_its_own_so_the_first_write_decides_when_to_commit():
    with connect_or_skip() as conn:
        assert conn.info.transaction_status.name == "IDLE"
        assert conn.autocommit is False


@pytest.mark.db
def test_never_falls_back_to_the_tables_of_the_first_area_when_the_schema_of_another_one_is_missing():
    with connect_or_skip("t_no_such_schema") as conn:
        assert conn.execute("select to_regclass('entities') as found").fetchone() == {"found": None}


@pytest.fixture
def elsewhere():
    conn = connect_or_skip(ELSEWHERE)
    try:
        conn.execute(f"create schema {ELSEWHERE}")
        tables = conn.execute("select tablename from pg_tables where schemaname = 'public'").fetchall()
        for table in (row["tablename"] for row in tables):
            conn.execute(f"create table {ELSEWHERE}.{table} (like public.{table} including all)")
        conn.execute(f"insert into {ELSEWHERE}.cities select * from public.cities")
        conn.execute(f"insert into {ELSEWHERE}.categories select * from public.categories")
        yield RolledBackRepository(conn)
    finally:
        conn.rollback()
        conn.close()


@pytest.mark.db
def test_a_whole_run_reads_and_writes_only_the_schema_of_its_area(elsewhere):
    conn = elsewhere.conn
    count = "select (select count(*) from {0}.entities) + (select count(*) from {0}.sources) as n"
    before = conn.execute(count.format("public")).fetchone()
    runner = Runner(repo=elsewhere, fetcher=None, store=MemoryStore(), today=lambda: date(2026, 12, 9))
    branch = library(external_key="lib-2", name="テスト図書館分館")
    adapter = FakeAdapter(spec("t-elsewhere", True), [library(), branch])
    summary = runner.run(adapter)
    assert (summary.created, summary.errors) == (2, 0)
    adapter.records, adapter.body = [library(hours_text="10:00〜18:00"), branch], b"v2"
    assert runner.run(adapter).updated == 1
    scan_duplicates(elsewhere)
    assert conn.execute(count.format(ELSEWHERE)).fetchone() == {"n": 3}
    assert conn.execute(count.format("public")).fetchone() == before
