"""Static checks for database/physical/*.sql (no database needed).

They catch the typos that otherwise only show up when the script is executed:
a stray word before the first comment, a course code in the schedule that does
not exist in ``course`` (the JOIN would silently drop that row), a malformed
timestamp, or a classroom that is not just a room code.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((ROOT / "migrations").glob("*.sql"))
PHYSICAL = ROOT / "database" / "physical"
SEED = (PHYSICAL / "seed.sql").read_text(encoding="utf-8")

ROOM_CODE = re.compile(r"^[A-Z]{1,3} ?\d{3}$")  # e.g. "HU 208", "G 301", "G123"


def _first_statement_line(sql: str) -> str:
    return next(line for line in sql.splitlines() if line.strip())


def _course_codes() -> list[str]:
    block = SEED.split("INSERT INTO course", 1)[1].split(";", 1)[0]
    return re.findall(r"\(\s*'([^']+)'\s*,\s*'[^']*'\s*\)", block)


def _schedule_rows() -> list[tuple[str, str | None, str | None, str | None]]:
    block = SEED.split("FROM (VALUES", 1)[1].split(") AS v", 1)[0]
    value = r"(NULL|'[^']*')"
    rows = re.findall(
        rf"\(\s*'([^']+)'\s*,\s*{value}\s*,\s*{value}\s*,\s*{value}\s*\)", block
    )
    return [
        (code, *(None if v == "NULL" else v.strip("'") for v in (start, end, room)))
        for code, start, end, room in rows
    ]


def test_sql_scripts_start_with_a_comment() -> None:
    scripts = [(path.name, path.read_text(encoding="utf-8")) for path in MIGRATIONS]
    scripts.append(("seed.sql", SEED))
    for name, sql in scripts:
        assert _first_statement_line(sql).startswith("--"), (
            f"{name} must start with a comment"
        )


def test_sql_scripts_have_balanced_parentheses_and_end_with_semicolon() -> None:
    scripts = [(path.name, path.read_text(encoding="utf-8")) for path in MIGRATIONS]
    scripts.append(("seed.sql", SEED))
    for name, sql in scripts:
        code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
        assert code.count("(") == code.count(")"), f"unbalanced parentheses in {name}"
        assert code.strip().endswith(";"), f"{name} must end with ';'"


def test_seed_has_unique_course_codes() -> None:
    codes = _course_codes()
    assert len(codes) >= 1
    assert len(codes) == len(set(codes))
    assert all(len(code) <= 20 for code in codes)  # course_code VARCHAR(20)


def test_every_schedule_row_references_an_existing_course() -> None:
    codes = set(_course_codes())
    rows = _schedule_rows()
    assert rows, "no schedule rows found in seed.sql"
    unknown = [code for code, *_ in rows if code not in codes]
    assert unknown == [], f"course codes missing from the course INSERT: {unknown}"


def test_every_course_has_at_most_one_schedule_row_per_slot() -> None:
    rows = _schedule_rows()
    slots = [(code, start) for code, start, _end, _room in rows if start is not None]
    assert len(slots) == len(set(slots))


def test_schedule_times_are_valid_wib_and_end_after_start() -> None:
    for code, start, end, _room in _schedule_rows():
        assert (start is None) == (end is None), (
            f"{code}: start/end must both be set or both NULL"
        )
        if start is None or end is None:
            continue
        assert start.endswith("+07:00") and end.endswith("+07:00"), (
            f"{code}: use WIB offset +07:00"
        )
        start_dt, end_dt = datetime.fromisoformat(start), datetime.fromisoformat(end)
        assert start_dt.utcoffset() == timedelta(hours=7)
        assert end_dt > start_dt, f"{code}: end must be after start"


def test_classrooms_are_plain_room_codes() -> None:
    for code, start, _end, room in _schedule_rows():
        if room is None:
            assert start is None, f"{code}: has a time but no classroom"
            continue
        assert ROOM_CODE.match(room), f"{code}: unexpected classroom format {room!r}"
        assert len(room) <= 100  # class_loc VARCHAR(100)
