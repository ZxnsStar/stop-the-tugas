"""PostgreSQL-backed service operations for the documented versioned API."""

from __future__ import annotations

from contextlib import AbstractContextManager, closing
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from werkzeug.datastructures import FileStorage

from app.models import agenda, course, db, material, push_subscription, reminder
from app.services.materials_service import validate_pdf
from app.services.object_storage import (
    ObjectStorageNotConfiguredError,
    S3ObjectStorage,
)
from app.services.reminder_service import build_reminders

WIB = ZoneInfo("Asia/Jakarta")


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Database timestamps must be timezone-aware.")
        return value.astimezone(WIB).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _json_record(row: dict[str, Any]) -> dict[str, Any]:
    return {key: _json_value(value) for key, value in row.items()}


def _material_record(row: dict[str, Any]) -> dict[str, Any]:
    record = _json_record(row)
    record["file_url"] = record["file_pth"]
    return record


class PostgresApiServices:
    """Implement supported API operations with the existing PostgreSQL models."""

    def __init__(
        self, database_url: str, object_storage: S3ObjectStorage | None = None
    ) -> None:
        if not database_url:
            raise ValueError("DATABASE_URL is required for PostgreSQL API services.")
        self.database_url = database_url
        self.object_storage = object_storage

    def _object_storage(self) -> S3ObjectStorage:
        if self.object_storage is None:
            raise ObjectStorageNotConfiguredError(
                "S3-compatible object storage is not configured."
            )
        return self.object_storage

    def _connection(self) -> AbstractContextManager[db.Connection]:
        return closing(db.get_connection(self.database_url))

    def list_courses(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            return [_json_record(row) for row in course.list_courses(conn)]

    def list_agendas_month(self, year: int, month: int) -> list[str]:
        with self._connection() as conn:
            return [
                day.isoformat()
                for day in agenda.list_dates_with_agenda(conn, year, month)
            ]

    def list_agendas_day(self, date_value: str) -> list[dict[str, Any]]:
        target = date.fromisoformat(date_value)
        with self._connection() as conn:
            rows = agenda.list_agendas_on_date(conn, target)
            return [_json_record(row) for row in rows]

    def create_agenda(self, payload: dict[str, Any]) -> dict[str, Any]:
        course_id = payload.get("course_id")
        agenda_type = payload["agenda_typ"]
        event_at = (
            payload["deadline_dttm"]
            if agenda_type == "TUGAS"
            else payload["start_dttm"]
        )
        with self._connection() as conn, db.transaction(conn):
            if course_id is not None and course.get_course(conn, course_id) is None:
                raise LookupError("Mata kuliah tidak ditemukan.")
            created = agenda.create_agenda(
                conn,
                title=payload["title"],
                agenda_typ=agenda_type,
                creator=payload["creator"],
                course_id=course_id,
                description=payload.get("description"),
                start_dttm=payload.get("start_dttm"),
                end_dttm=payload.get("end_dttm"),
                deadline_dttm=payload.get("deadline_dttm"),
                class_loc=payload.get("class_loc"),
            )
            reminders = build_reminders(
                str(created["agenda_id"]), agenda_type, event_at
            )
            reminder.create_reminders(
                conn,
                int(created["agenda_id"]),
                [(item.kind, item.scheduled_at) for item in reminders],
            )
            result = agenda.get_agenda(conn, int(created["agenda_id"]))
            if result is None:
                raise RuntimeError("Created agenda could not be read back.")
            return _json_record(result)

    def delete_agenda(self, agenda_id: int) -> bool:
        with self._connection() as conn, db.transaction(conn):
            return agenda.delete_agenda(conn, agenda_id)

    def list_materials(self, course_id: int | None) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = material.list_materials(conn, course_id)
            return [_material_record(row) for row in rows]

    def upload_material(
        self, *, course_id: int, title: str, creator: str, file: FileStorage
    ) -> dict[str, Any]:
        object_storage = self._object_storage()
        content = file.read()
        file_name = file.filename or ""
        content_type = file.mimetype or ""
        file_size = validate_pdf(file_name, content_type, content)

        with self._connection() as conn, db.transaction(conn):
            if course.get_course(conn, course_id) is None:
                raise LookupError("Mata kuliah tidak ditemukan.")
            created = material.create_material(
                conn,
                title=title,
                file_nm=file_name,
                file_sz=file_size,
                mime_type="application/pdf",
                course_id=course_id,
                creator=creator,
            )
            object_storage.put_pdf(int(created["material_id"]), content)
            result = material.get_material(conn, int(created["material_id"]))
            if result is None:
                raise RuntimeError("Created material could not be read back.")
            return _material_record(result)

    def get_material(self, material_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = material.get_material(conn, material_id)
            return _material_record(row) if row is not None else None

    def get_material_file(self, material_id: int) -> tuple[bytes, str] | None:
        object_storage = self._object_storage()
        with self._connection() as conn:
            row = material.get_material_file(conn, material_id)
            if row is None:
                return None
            return object_storage.get_pdf(material_id), row["file_nm"]

    def delete_material(self, material_id: int) -> bool:
        object_storage = self._object_storage()
        with self._connection() as conn, db.transaction(conn):
            row = material.get_material_file(conn, material_id)
            if row is None:
                return False
            object_storage.delete_pdf(material_id)
            return material.delete_material(conn, material_id) is not None

    def save_subscription(self, payload: dict[str, str]) -> dict[str, Any]:
        with self._connection() as conn, db.transaction(conn):
            row = push_subscription.save_subscription(
                conn,
                endpoint=payload["endpoint"],
                p256dh=payload["p256dh"],
                auth=payload["auth"],
            )
            return {
                key: _json_value(row[key])
                for key in ("subscription_id", "endpoint", "created_at")
            }

    def delete_subscription(self, endpoint: str) -> bool:
        with self._connection() as conn, db.transaction(conn):
            return push_subscription.delete_subscription_by_endpoint(conn, endpoint)
