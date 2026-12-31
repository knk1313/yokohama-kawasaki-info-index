import json
import re
from pathlib import Path

import pytest

from info_pipeline.area import AREAS, Area
from info_pipeline.area_schema import SUPABASE, in_schema, migrate, migrations, private_schema, seed
from tests.local_db import connect_or_skip

SCRATCH = "t_area_schema"
PGTAP = sorted((SUPABASE / "tests" / "database").glob("*.sql"))


def another_area(**changes) -> Area:
    facts = json.loads((AREAS / "yokohama-kawasaki" / "area.json").read_text(encoding="utf-8"))
    return Area.model_validate({"id": "yokohama-kawasaki", **facts, "schema": SCRATCH, **changes})


def test_moves_every_name_of_the_two_own_schemas_and_nothing_else():
    sql = "create schema if not exists private; grant usage on schema public to anon; select private.f(public.t.a)"
    moved = "create schema if not exists x_private; grant usage on schema x to anon; select x_private.f(x.t.a)"
    assert in_schema(sql, "x") == moved


@pytest.mark.parametrize(
    "sql",
    [
        "revoke execute on function f from public, anon",
        "insert into storage.buckets (id, name, public) values ('raw', 'raw', false)",
        "select extensions.st_x(p) from auth.users",
        "select is_public_entity(republic.a)",
    ],
)
def test_leaves_the_role_named_public_the_columns_and_the_schemas_of_supabase_alone(sql):
    assert in_schema(sql, "x") == sql


def test_changes_nothing_for_the_first_area_which_keeps_the_public_schema():
    for _, sql in migrations():
        assert in_schema(sql, "public") == sql


def test_no_migration_or_seed_names_the_public_schema_in_a_way_that_would_stay_behind():
    for path in [*(SUPABASE / "migrations").glob("*.sql"), SUPABASE / "seed.sql", *AREAS.glob("*/seed.sql")]:
        moved = in_schema(path.read_text(encoding="utf-8"), "x")
        assert not re.search(r"\"public\"|'(?:public|private)'|set search_path (?:=|to) '?[a-z]", moved), path.name


def test_the_versions_are_the_ones_of_the_supabase_cli_in_order():
    versions = [version for version, _ in migrations()]
    assert versions == sorted(versions) and len(set(versions)) == len(versions) > 20
    assert all(re.fullmatch(r"\d{14}", version) for version in versions)


def test_refuses_the_public_schema_since_the_supabase_cli_keeps_its_own_record_there():
    with pytest.raises(ValueError, match="public"):
        migrate(None, another_area(schema="public"))


SHAPE = {
    "columns": """
        select table_name, column_name, coalesce(domain_name, udt_name) as type, is_nullable, column_default
        from information_schema.columns where table_schema = %(schema)s and table_name <> 'schema_migrations'""",
    "constraints": """
        select conrelid::regclass::text as t, conname, pg_get_constraintdef(oid) as def from pg_constraint
        where connamespace = %(schema)s::regnamespace and conrelid <> 0
          and conrelid::regclass::text not like '%%schema_migrations'""",
    "indexes": "select tablename, indexname, indexdef from pg_indexes where schemaname = %(schema)s "
    "and tablename <> 'schema_migrations'",
    "functions": """
        select proname, pg_get_functiondef(oid) as def, coalesce(proacl::text, '') as acl from pg_proc
        where pronamespace = %(schema)s::regnamespace""",
    "policies": "select tablename, policyname, roles::text, cmd, qual, with_check from pg_policies "
    "where schemaname = %(schema)s",
    "triggers": """
        select tgrelid::regclass::text as t, tgname, pg_get_triggerdef(oid) as def from pg_trigger
        where not tgisinternal
          and tgrelid in (select oid from pg_class where relnamespace = %(schema)s::regnamespace)""",
    "tables": """
        select relname, relrowsecurity, has_table_privilege('anon', oid, 'select') as anon,
          has_table_privilege('anon', oid, 'insert') as anon_write,
          has_table_privilege('authenticated', oid, 'insert') as authenticated,
          has_table_privilege('service_role', oid, 'insert') as service
        from pg_class where relnamespace = %(schema)s::regnamespace and relkind in ('r', 'v')
          and relname <> 'schema_migrations'""",
}


def shape(conn, schema: str) -> dict[str, list[str]]:
    found = {}
    for own, name in (("public", schema), ("private", private_schema(schema))):
        for part, query in SHAPE.items():
            rows = conn.execute(query, {"schema": name}).fetchall()
            text = [json.dumps(row, ensure_ascii=False, default=str) for row in rows]
            for other, moved in (("private", private_schema(schema)), ("public", schema)):
                text = [re.sub(rf"\b{moved}\.", f"{other}.", line) for line in text]
            found[f"{own} {part}"] = sorted(line.replace("public.", "") for line in text)
    return found


@pytest.fixture(scope="module")
def built():
    with connect_or_skip() as conn:
        conn.execute(f"drop schema if exists {SCRATCH} cascade")
        conn.execute(f"drop schema if exists {private_schema(SCRATCH)} cascade")
        conn.commit()
        before = conn.execute("select count(*) as n, max(updated_at) as t from public.entities").fetchone()
        area = another_area()
        added = migrate(conn, area)
        seed(conn, area)
        conn.commit()
        try:
            yield conn, area, added, before
        finally:
            conn.rollback()
            conn.execute(f"drop schema {SCRATCH} cascade")
            conn.execute(f"drop schema {private_schema(SCRATCH)} cascade")
            conn.commit()


@pytest.mark.db
def test_the_schema_of_an_area_has_the_same_tables_rules_functions_and_rights_as_the_first_one(built):
    conn, _, added, _ = built
    assert added == [version for version, _ in migrations()]
    ours, first = shape(conn, SCRATCH), shape(conn, "public")
    assert first["public columns"] and first["public policies"] and first["private functions"]
    for part in first:
        assert ours[part] == first[part], part


@pytest.mark.db
def test_nothing_in_the_schema_of_an_area_still_reads_the_schemas_of_the_first_one(built):
    conn, *_ = built
    kinds = [kind for kind in SHAPE if kind != "tables"]
    for schema in (SCRATCH, private_schema(SCRATCH)):
        for kind in kinds:
            for row in conn.execute(SHAPE[kind], {"schema": schema}).fetchall():
                assert not re.search(r"\b(?:public|private)\.", json.dumps(row, default=str)), row


@pytest.mark.db
def test_a_second_run_applies_nothing_again_and_a_new_migration_alone(built):
    conn, area, _, _ = built
    assert migrate(conn, area) == []
    seed(conn, area)
    later = [*migrations(), ("99990101000000", "create table public.later (id int)")]
    assert migrate(conn, area, later) == ["99990101000000"]
    assert conn.execute(f"select to_regclass('{SCRATCH}.later') as t, to_regclass('public.later') as p").fetchone() == {
        "t": f"{SCRATCH}.later",
        "p": None,
    }
    conn.execute(f"drop table {SCRATCH}.later")
    conn.commit()


@pytest.mark.db
def test_a_migration_that_fails_leaves_nothing_behind_and_is_tried_again_next_time(built):
    conn, area, _, _ = built
    broken = [*migrations(), ("99990102000000", "create table public.half (id int); select no_such_function()")]
    with pytest.raises(Exception, match="no_such_function"):
        migrate(conn, area, broken)
    conn.rollback()
    assert conn.execute(f"select to_regclass('{SCRATCH}.half') as t").fetchone() == {"t": None}
    assert migrate(conn, area, [*migrations(), ("99990102000000", "select 1")]) == ["99990102000000"]


@pytest.mark.db
def test_the_rows_of_the_first_area_stay_as_they_were(built):
    conn, _, _, before = built
    now = conn.execute("select count(*) as n, max(updated_at) as t from public.entities").fetchone()
    assert now == before


@pytest.mark.db
@pytest.mark.parametrize("path", PGTAP, ids=[path.name.split(".")[0] for path in PGTAP])
def test_the_database_contracts_of_the_first_area_hold_in_the_schema_of_another(built, path: Path):
    conn, *_ = built
    conn.rollback()
    results = []
    with conn.cursor() as cursor:
        sql = in_schema(path.read_text(encoding="utf-8"), SCRATCH)
        cursor.execute(sql.replace("'public'", f"'{SCRATCH}'").replace("'private'", f"'{private_schema(SCRATCH)}'"))
        while True:
            if cursor.description:
                results += [str(value) for row in cursor.fetchall() for value in row.values()]
            if not cursor.nextset():
                break
    conn.rollback()
    lines = [line for result in results for line in result.splitlines()]
    assert sum(line.startswith("ok") for line in lines) > 0
    assert [line for line in lines if line.startswith("not ok") or "Looks like" in line] == []
