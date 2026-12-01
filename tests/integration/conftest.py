"""Fixtures for integration tests that run against a real PostgreSQL database.

These tests are skipped unless ``TEST_DATABASE_URL`` is set, so CI and local
runs without a database stay green. Use a local PostgreSQL or a dedicated Neon
branch (never production) and prefer a *direct* (non-pooled) connection string,
because the fixtures rely on ``SET search_path`` staying in effect.

Isolation: the session creates a throw-away schema ``test_<random>``, applies
the numbered files in ``migrations/`` inside it, and drops it afterwards.
Existing tables in the target database are never touched.

Example::

    export TEST_DATABASE_URL="postgresql://user:password@localhost:5432/stt_test"
    pytest tests/integration -v
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILES = sorted((ROOT / "migrations").glob("*.sql"))
SEED_SQL = ROOT / "database" / "physical" / "seed.sql"
TABLES = "reminder, agenda, material, push_subscription, course"


@pytest.fixture(scope="session")
def postgres_driver():
    """Return psycopg when a database-backed integration test needs it."""
    return pytest.importorskip("psycopg")


@pytest.fixture(scope="session")
def database_url(postgres_driver) -> str:
    """Return the test database URL or skip the test."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    return url


@pytest.fixture(scope="session")
def schema_name(database_url: str, postgres_driver) -> Iterator[str]:
    """Create an isolated schema with the project DDL, drop it at the end."""
    name = f"test_{uuid.uuid4().hex[:8]}"  # hex only, safe to embed in SQL
    with postgres_driver.connect(database_url) as setup:
        setup.execute(f"CREATE SCHEMA {name}")
        setup.execute(f"SET search_path TO {name}")
        for migration in MIGRATION_FILES:
            setup.execute(migration.read_text(encoding="utf-8"))
    yield name
    with postgres_driver.connect(database_url) as teardown:
        teardown.execute(f"DROP SCHEMA {name} CASCADE")


@pytest.fixture
def open_connection(
    database_url: str, schema_name: str, postgres_driver
) -> Iterator[Callable[[], Any]]:
    """Return a factory that opens connections bound to the test schema."""
    opened: list[Any] = []

    def _open() -> Any:
        connection = postgres_driver.connect(database_url)
        connection.execute(f"SET search_path TO {schema_name}")
        connection.commit()
        opened.append(connection)
        return connection

    yield _open
    for connection in opened:
        connection.close()


@pytest.fixture
def conn(open_connection: Callable[[], Any]) -> Iterator[Any]:
    """Connection for one test; all data is wiped afterwards (even committed rows)."""
    connection = open_connection()
    yield connection
    connection.rollback()
    connection.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    connection.commit()
