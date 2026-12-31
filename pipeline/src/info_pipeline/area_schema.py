import re
from collections.abc import Sequence
from pathlib import Path

import psycopg

from info_pipeline.area import AREAS, Area

SUPABASE = AREAS.parent / "supabase"
OWN_SCHEMAS = re.compile(r"\b(public|private)\.|\bschema ((?:if not exists )?)(public|private)\b")


def private_schema(schema: str) -> str:
    return "private" if schema == "public" else f"{schema}_private"


def in_schema(sql: str, schema: str) -> str:
    names = {"public": schema, "private": private_schema(schema)}
    return OWN_SCHEMAS.sub(
        lambda found: f"{names[found[1]]}." if found[1] else f"schema {found[2]}{names[found[3]]}", sql
    )


def migrations(folder: Path = SUPABASE / "migrations") -> list[tuple[str, str]]:
    return [(path.name.split("_")[0], path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.sql"))]


def _applied(conn: psycopg.Connection, schema: str) -> set[str]:
    private = private_schema(schema)
    with conn.transaction():
        conn.execute(f"create schema if not exists {schema}")
        conn.execute(f"create schema if not exists {private}")
        conn.execute(
            f"create table if not exists {private}.schema_migrations "
            "(version text primary key, applied_at timestamptz not null default now())"
        )
        rows = conn.execute(f"select version from {private}.schema_migrations").fetchall()
    return {row["version"] for row in rows}


def seed(conn: psycopg.Connection, area: Area) -> None:
    with conn.transaction():
        for path in (SUPABASE / "seed.sql", AREAS / area.id / "seed.sql"):
            conn.execute(in_schema(path.read_text(encoding="utf-8"), area.schema_name))


def migrate(conn: psycopg.Connection, area: Area, all_migrations: Sequence[tuple[str, str]] | None = None) -> list[str]:
    schema = area.schema_name
    if schema == "public":
        raise ValueError("the public schema is migrated by the Supabase CLI")
    known = _applied(conn, schema)
    added = []
    for version, sql in migrations() if all_migrations is None else all_migrations:
        if version in known:
            continue
        with conn.transaction():
            conn.execute(in_schema(sql, schema))
            conn.execute(f"insert into {private_schema(schema)}.schema_migrations (version) values (%s)", (version,))
        added.append(version)
    conn.execute("notify pgrst, 'reload schema'")
    conn.commit()
    return added
