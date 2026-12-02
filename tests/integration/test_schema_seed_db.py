"""Integration tests for the migrations and seed.sql (PostgreSQL).

Runs the real DDL in an isolated schema (see ``conftest.py``) and checks the
behaviour CONTRIBUTING.md asks for: ``TIMESTAMPTZ`` columns, ``ON DELETE CASCADE``
reminder cleanup, ``claimed_at`` + ``FOR UPDATE SKIP LOCKED`` cron claiming,
PDF <= 10 MB constraints, and that ``seed.sql`` loads cleanly.

Skipped automatically when ``TEST_DATABASE_URL`` is not set.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

psycopg = pytest.importorskip("psycopg")
errors = psycopg.errors

SEED_SQL = Path(__file__).resolve().parents[2] / "database" / "physical" / "seed.sql"
WIB = timezone(timedelta(hours=7))

COURSE_SCHEDULE_QUERY = """
SELECT c.course_code AS kode_mk,
       c.course_name AS mata_kuliah,
       a.start_dttm AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
       a.class_loc AS ruangan
FROM course c
LEFT JOIN agenda a ON c.course_id = a.course_id
ORDER BY a.start_dttm ASC NULLS LAST
"""


def insert_course(conn: Any, code: str = "TST101") -> int:
    row = conn.execute(
        "INSERT INTO course (course_code, course_name) VALUES (%s, 'Test') "
        "RETURNING course_id",
        (code,),
    ).fetchone()
    return int(row[0])


def insert_class(conn: Any, course_id: int | None, start: datetime) -> int:
    row = conn.execute(
        "INSERT INTO agenda (title, agenda_typ, start_dttm, end_dttm, class_loc, "
        "course_id, creator) VALUES ('Kuliah', 'KULIAH', %s, %s, 'HU 208', %s, 'tester') "
        "RETURNING agenda_id",
        (start, start + timedelta(minutes=100), course_id),
    ).fetchone()
    return int(row[0])


def insert_reminder(conn: Any, agenda_id: int, kind: str, when: datetime) -> int:
    row = conn.execute(
        "INSERT INTO reminder (reminder_typ, scheduled_at, agenda_id) "
        "VALUES (%s, %s, %s) RETURNING reminder_id",
        (kind, when, agenda_id),
    ).fetchone()
    return int(row[0])


def insert_material(conn: Any, course_id: int, size: int, mime: str) -> None:
    conn.execute(
        "INSERT INTO material (title, file_nm, file_pth, file_sz, mime_type, "
        "course_id, creator) VALUES ('t', 'a.pdf', '/api/v1/materials/1/file', "
        "%s, %s, %s, 'x')",
        (size, mime, course_id),
    )


def scalar(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    return conn.execute(sql, params).fetchone()[0]


# ---------------------------------------------------------------- structure
def test_all_mvp_tables_exist_and_there_is_no_user_table(conn: Any) -> None:
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = current_schema()"
    ).fetchall()
    assert {r[0] for r in rows} == {
        "course",
        "push_subscription",
        "agenda",
        "material",
        "reminder",
    }


def test_every_time_column_is_timestamptz_in_the_database(conn: Any) -> None:
    rows = conn.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND column_name ~ '(_at|_dttm)$'"
    ).fetchall()
    assert rows, "no time columns found"
    assert {r[2] for r in rows} == {"timestamp with time zone"}


def test_partial_index_for_unclaimed_reminders_exists(conn: Any) -> None:
    definition = scalar(
        conn,
        "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() "
        "AND indexname = 'reminder_due_unclaimed_idx'",
    )
    assert "claimed_at IS NULL" in definition


def test_primary_keys_are_generated_always(conn: Any) -> None:
    with pytest.raises(errors.GeneratedAlways):
        conn.execute(
            "INSERT INTO course (course_id, course_code, course_name) "
            "VALUES (99, 'X1', 'Manual id')"
        )


# -------------------------------------------------------------- constraints
def test_course_code_must_be_unique(conn: Any) -> None:
    insert_course(conn, "SVRI261105")
    with pytest.raises(errors.UniqueViolation):
        insert_course(conn, "SVRI261105")


@pytest.mark.parametrize(
    "sql",
    [
        # agenda_typ outside TUGAS / KULIAH
        "INSERT INTO agenda (title, agenda_typ, creator) VALUES ('x', 'UJIAN', 'a')",
        # end before start
        (
            "INSERT INTO agenda (title, agenda_typ, start_dttm, end_dttm, creator) "
            "VALUES ('x', 'KULIAH', '2026-12-07 10:00+07', '2026-12-07 09:00+07', 'a')"
        ),
    ],
)
def test_agenda_check_constraints(conn: Any, sql: str) -> None:
    with pytest.raises(errors.CheckViolation):
        conn.execute(sql)


@pytest.mark.parametrize(
    ("size", "mime"),
    [
        (10485761, "application/pdf"),  # 10 MB + 1 byte
        (0, "application/pdf"),
        (1024, "image/png"),
    ],
)
def test_material_rejects_invalid_files(conn: Any, size: int, mime: str) -> None:
    course_id = insert_course(conn)
    with pytest.raises(errors.CheckViolation):
        insert_material(conn, course_id, size, mime)


def test_material_accepts_exactly_10_mb_pdf(conn: Any) -> None:
    course_id = insert_course(conn)
    insert_material(conn, course_id, 10485760, "application/pdf")
    assert scalar(conn, "SELECT count(*) FROM material") == 1


def test_material_schema_stores_file_endpoint_not_binary_content(conn: Any) -> None:
    columns = {
        row[0]
        for row in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'material'"
        ).fetchall()
    }

    assert "file_pth" in columns
    assert "file_data" not in columns


def test_course_with_material_cannot_be_deleted(conn: Any) -> None:
    course_id = insert_course(conn)
    insert_material(conn, course_id, 1024, "application/pdf")
    with pytest.raises(errors.ForeignKeyViolation):
        conn.execute("DELETE FROM course WHERE course_id = %s", (course_id,))


# ------------------------------------------------------- cascade and cron claim
def test_deleting_an_agenda_deletes_its_reminders(conn: Any) -> None:
    agenda_id = insert_class(conn, None, datetime(2026, 12, 10, 9, 15, tzinfo=WIB))
    insert_reminder(conn, agenda_id, "H-1", datetime(2026, 12, 9, 19, 0, tzinfo=WIB))
    insert_reminder(conn, agenda_id, "H-30M", datetime(2026, 12, 10, 8, 45, tzinfo=WIB))
    assert scalar(conn, "SELECT count(*) FROM reminder") == 2

    conn.execute("DELETE FROM agenda WHERE agenda_id = %s", (agenda_id,))

    assert scalar(conn, "SELECT count(*) FROM reminder") == 0


def test_cron_claim_does_not_deliver_the_same_reminder_twice(
    conn: Any, open_connection: Any
) -> None:
    now = datetime.now(WIB)
    agenda_id = insert_class(conn, None, now + timedelta(hours=2))
    insert_reminder(conn, agenda_id, "H-30M", now - timedelta(minutes=5))
    conn.commit()

    claim = (
        "SELECT reminder_id FROM reminder "
        "WHERE claimed_at IS NULL AND scheduled_at <= now() "
        "ORDER BY scheduled_at FOR UPDATE SKIP LOCKED"
    )
    other = open_connection()

    first = conn.execute(claim).fetchall()  # locks the row, transaction stays open
    second = other.execute(claim).fetchall()  # overlapping cron run
    assert len(first) == 1
    assert second == []  # skipped, not blocked and not duplicated

    conn.execute(
        "UPDATE reminder SET claimed_at = now() WHERE reminder_id = %s", first[0]
    )
    conn.commit()
    other.rollback()
    assert other.execute(claim).fetchall() == []  # now filtered by claimed_at
    other.rollback()


# ------------------------------------------------------------------------ seed
def load_seed(conn: Any) -> None:
    conn.execute(SEED_SQL.read_text(encoding="utf-8"))


def test_seed_sql_loads_cleanly(conn: Any) -> None:
    load_seed(conn)
    assert scalar(conn, "SELECT count(*) FROM course") > 0
    assert scalar(conn, "SELECT count(*) FROM agenda WHERE course_id IS NULL") == 0
    assert scalar(conn, "SELECT count(*) FROM push_subscription") == 0


def test_seed_creates_one_h30m_reminder_per_timed_class(conn: Any) -> None:
    load_seed(conn)
    timed_classes = scalar(
        conn,
        "SELECT count(*) FROM agenda WHERE agenda_typ = 'KULIAH' "
        "AND start_dttm IS NOT NULL",
    )
    assert timed_classes > 0
    assert scalar(conn, "SELECT count(*) FROM reminder") == timed_classes
    wrong_time = scalar(
        conn,
        "SELECT count(*) FROM reminder r JOIN agenda a USING (agenda_id) "
        "WHERE r.reminder_typ <> 'H-30M' "
        "OR r.scheduled_at <> a.start_dttm - INTERVAL '30 minutes'",
    )
    assert wrong_time == 0


def test_course_schedule_query_lists_every_course_with_unscheduled_last(
    conn: Any,
) -> None:
    load_seed(conn)
    rows = conn.execute(COURSE_SCHEDULE_QUERY).fetchall()

    codes = {r[0] for r in rows}
    all_codes = {r[0] for r in conn.execute("SELECT course_code FROM course")}
    assert codes == all_codes  # LEFT JOIN keeps courses without a schedule

    starts = [r[2] for r in rows]
    if None in starts:
        first_null = starts.index(None)
        assert all(s is None for s in starts[first_null:])  # NULLS LAST
