"""Static checks for the ordered database migrations (no database needed).

They protect the rules from CONTRIBUTING.md / AGENTS.md that live in the DDL:
no users table, ``TIMESTAMPTZ`` everywhere, ``ON DELETE CASCADE`` reminder
cleanup, ``claimed_at`` for cron locking, PDF <= 10 MB for materials, and the
indexes behind calendar queries and cron dispatch. Real behaviour is covered by
``tests/integration/test_schema_seed_db.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
MIGRATION_FILES = sorted(MIGRATIONS_DIR.glob("*.sql"))
RAW = "\n".join(path.read_text(encoding="utf-8") for path in MIGRATION_FILES)

EXPECTED_TABLES = {"course", "push_subscription", "agenda", "material", "reminder"}
EXPECTED_MIGRATIONS = [
    "001_course.sql",
    "002_push_subscription.sql",
    "003_agenda.sql",
    "004_material.sql",
    "005_reminder.sql",
]
NOT_COLUMNS = ("CONSTRAINT", "PRIMARY", "UNIQUE", "FOREIGN", "CHECK")


def _flat(sql: str) -> str:
    """Drop comments and collapse whitespace so statements are easy to match."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = "\n".join(line.split("--", 1)[0] for line in no_block.splitlines())
    return re.sub(r"\s+", " ", no_line).strip()


def _split_top_level(body: str) -> list[str]:
    """Split a CREATE TABLE body on commas that are not inside parentheses."""
    parts, depth, current = [], 0, []
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    parts.append("".join(current).strip())
    return [part for part in parts if part]


FLAT = _flat(RAW)
TABLES: dict[str, list[str]] = {
    name: _split_top_level(body)
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\);", FLAT)
}
COLUMNS: dict[str, dict[str, str]] = {
    table: {
        definition.split(" ", 1)[0]: definition.split(" ", 1)[1]
        for definition in definitions
        if not definition.startswith(NOT_COLUMNS)
    }
    for table, definitions in TABLES.items()
}
CONSTRAINTS: dict[str, list[str]] = {
    table: [d for d in definitions if d.startswith(NOT_COLUMNS)]
    for table, definitions in TABLES.items()
}
INDEXES = re.findall(
    r"CREATE INDEX (\w+) ON (\w+) \((\w+)\)(?: WHERE ([^;]+))?;",
    FLAT,
)


def test_schema_defines_exactly_the_mvp_tables() -> None:
    assert set(TABLES) == EXPECTED_TABLES


def test_migrations_are_one_table_each_in_foreign_key_order() -> None:
    assert [path.name for path in MIGRATION_FILES] == EXPECTED_MIGRATIONS
    assert [
        re.findall(r"CREATE TABLE (\w+)", _flat(path.read_text(encoding="utf-8")))[0]
        for path in MIGRATION_FILES
    ] == ["course", "push_subscription", "agenda", "material", "reminder"]


def test_schema_has_no_user_table_or_user_columns() -> None:
    # MVP has no login system: no users table and no USER foreign keys.
    assert not [name for name in TABLES if "user" in name.lower()]
    for table, columns in COLUMNS.items():
        assert not [c for c in columns if c.lower().startswith("user")], table


def test_schema_has_no_oracle_leftovers() -> None:
    upper = FLAT.upper()
    for oracle_type in ("VARCHAR2", "CLOB", "NUMBER(", "TIMESTAMP WITH TIME ZONE"):
        assert oracle_type not in upper, f"{oracle_type} should be converted"


def test_every_time_column_is_timestamptz() -> None:
    found: dict[str, str] = {}
    for table, columns in COLUMNS.items():
        for name, definition in columns.items():
            if name.endswith(("_at", "_dttm")):
                found[f"{table}.{name}"] = definition
                assert definition.startswith("TIMESTAMPTZ"), f"{table}.{name}"
    assert {
        "agenda.start_dttm",
        "agenda.end_dttm",
        "agenda.deadline_dttm",
        "agenda.created_at",
        "reminder.scheduled_at",
        "reminder.claimed_at",
        "material.uploaded_at",
        "push_subscription.created_at",
    } <= set(found)
    assert not re.search(r"\bTIMESTAMP\b", FLAT), "plain TIMESTAMP has no time zone"


def test_every_table_has_an_identity_primary_key() -> None:
    for table in TABLES:
        assert any(
            c.startswith("CONSTRAINT") and "PRIMARY KEY" in c
            for c in CONSTRAINTS[table]
        )
        first_column = next(iter(COLUMNS[table].values()))
        assert "GENERATED ALWAYS AS IDENTITY" in first_column, table


def test_course_code_is_unique() -> None:
    assert any("UNIQUE (course_code)" in c for c in CONSTRAINTS["course"])


def test_agenda_type_is_limited_to_tugas_and_kuliah() -> None:
    assert any(
        "CHECK (agenda_typ IN ('TUGAS', 'KULIAH'))" in c for c in CONSTRAINTS["agenda"]
    )
    assert "class_loc" in COLUMNS["agenda"]  # classroom for KULIAH
    assert any("end_dttm >= start_dttm" in c for c in CONSTRAINTS["agenda"])


def test_agenda_course_is_optional_but_material_course_is_required() -> None:
    assert "NOT NULL" not in COLUMNS["agenda"]["course_id"]
    assert "NOT NULL" in COLUMNS["material"]["course_id"]


def test_reminder_is_deleted_with_its_agenda() -> None:
    expected = "FOREIGN KEY (agenda_id) REFERENCES agenda (agenda_id) ON DELETE CASCADE"
    assert any(expected in c for c in CONSTRAINTS["reminder"])
    assert "NOT NULL" in COLUMNS["reminder"]["agenda_id"]


def test_reminder_supports_cron_claiming() -> None:
    claimed = COLUMNS["reminder"]["claimed_at"]
    assert claimed.startswith("TIMESTAMPTZ")
    assert "NOT NULL" not in claimed  # NULL means "not claimed yet"
    assert "NOT NULL" in COLUMNS["reminder"]["scheduled_at"]


def test_material_only_accepts_pdf_up_to_10_mb() -> None:
    joined = " ".join(CONSTRAINTS["material"])
    assert "file_sz > 0" in joined
    assert "file_sz <= 10485760" in joined  # 10 * 1024 * 1024
    assert COLUMNS["material"]["file_pth"].startswith("TEXT")
    assert "file_data" not in COLUMNS["material"]
    assert "mime_type = 'application/pdf'" in joined


def test_foreign_key_columns_are_indexed() -> None:
    indexed = {(table, column) for _name, table, column, _where in INDEXES}
    assert {
        ("agenda", "course_id"),
        ("material", "course_id"),
        ("reminder", "agenda_id"),
    } <= indexed


def test_calendar_and_cron_indexes_exist() -> None:
    indexed = {(table, column) for _name, table, column, _where in INDEXES}
    assert {("agenda", "start_dttm"), ("agenda", "deadline_dttm")} <= indexed
    due = [
        (table, column, where)
        for name, table, column, where in INDEXES
        if name == "reminder_due_unclaimed_idx"
    ]
    assert due == [("reminder", "scheduled_at", "claimed_at IS NULL")]


def test_schema_contains_no_secrets_or_connection_strings() -> None:
    lowered = RAW.lower()
    for forbidden in (
        "postgres://",
        "postgresql://",
        "password",
        "private key",
        "vapid",
    ):
        assert forbidden not in lowered, forbidden
