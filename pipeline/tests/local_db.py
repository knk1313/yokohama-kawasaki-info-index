import os

import psycopg
import pytest

from info_pipeline.db import connect

LOCAL_DB = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


def connect_or_skip(schema: str | None = None) -> psycopg.Connection:
    named = os.environ.get("TEST_DATABASE_URL")
    try:
        return connect(named or LOCAL_DB, *([schema] if schema else []))
    except psycopg.OperationalError:
        if named:
            raise
        pytest.skip("local Supabase database is not running (supabase start)")
