"""Calendar and agenda API routes (Team C)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from flask import Blueprint, jsonify, request
from flask.typing import ResponseReturnValue

try:
    from .common import (
        error_response,
        require_adapter,
        require_json_object,
        success_response,
        unavailable,
    )
except ImportError:
    from common import (
        error_response,
        require_adapter,
        require_json_object,
        success_response,
        unavailable,
    )


VALID_AGENDA_TYPES = {"TUGAS", "KULIAH"}


def parse_iso_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a timezone offset")
    return parsed


def validate_agenda_payload(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, ResponseReturnValue | None]:
    agenda_type = payload.get("agenda_typ")
    title = payload.get("title")
    creator = payload.get("creator")

    if not isinstance(agenda_type, str) or agenda_type not in VALID_AGENDA_TYPES:
        return None, error_response(
            "validation_error", "agenda_typ harus TUGAS atau KULIAH.", 400
        )
    if not isinstance(title, str) or not title.strip():
        return None, error_response("validation_error", "title wajib diisi.", 400)
    if not isinstance(creator, str) or not creator.strip():
        return None, error_response("validation_error", "creator wajib diisi.", 400)

    course_id = payload.get("course_id")
    if course_id is not None and (
        isinstance(course_id, bool) or not isinstance(course_id, int) or course_id < 1
    ):
        return None, error_response(
            "validation_error", "course_id harus berupa integer positif atau null.", 400
        )

    normalized = dict(payload)
    normalized["title"] = title.strip()
    normalized["creator"] = creator.strip()

    for field in ("description", "class_loc"):
        value = payload.get(field)
        if value is not None and not isinstance(value, str):
            return None, error_response(
                "validation_error", f"{field} harus berupa teks atau null.", 400
            )

    time_fields = ("start_dttm", "end_dttm", "deadline_dttm")
    for field in time_fields:
        value = payload.get(field)
        if value is None:
            normalized[field] = None
            continue
        if not isinstance(value, str):
            return None, error_response(
                "validation_error", f"{field} harus berupa timestamp ISO-8601.", 400
            )
        try:
            normalized[field] = parse_iso_datetime(value)
        except ValueError:
            return None, error_response(
                "bad_request",
                f"{field} harus ISO-8601 dengan timezone offset.",
                400,
            )

    if agenda_type == "TUGAS":
        if normalized["deadline_dttm"] is None:
            return None, error_response(
                "validation_error", "deadline_dttm wajib diisi untuk TUGAS.", 400
            )
        if any(
            normalized.get(field) is not None
            for field in ("start_dttm", "end_dttm", "class_loc")
        ):
            return None, error_response(
                "validation_error",
                "start_dttm, end_dttm, dan class_loc harus null untuk TUGAS.",
                400,
            )
    else:
        if normalized["deadline_dttm"] is not None:
            return None, error_response(
                "validation_error",
                "deadline_dttm harus null untuk KULIAH.",
                400,
            )
        if normalized["start_dttm"] is None:
            return None, error_response(
                "validation_error", "start_dttm wajib diisi untuk KULIAH.", 400
            )
        class_loc = payload.get("class_loc")
        if not isinstance(class_loc, str) or not class_loc.strip():
            return None, error_response(
                "validation_error", "class_loc wajib diisi untuk KULIAH.", 400
            )
        normalized["class_loc"] = class_loc.strip()
        if (
            normalized["end_dttm"] is not None
            and normalized["end_dttm"] < normalized["start_dttm"]
        ):
            return None, error_response(
                "validation_error",
                "end_dttm tidak boleh lebih awal daripada start_dttm.",
                400,
            )
    return normalized, None


def create_blueprint(services: Any) -> Blueprint:
    blueprint = Blueprint("api_calendar", __name__)

    @blueprint.get("/api/v1/calendar/month")
    def calendar_month() -> ResponseReturnValue:
        try:
            year = int(request.args.get("year", ""))
            month = int(request.args.get("month", ""))
        except (TypeError, ValueError):
            return error_response(
                "bad_request", "year dan month harus berupa integer.", 400
            )
        if year < 1 or year > 9999 or month < 1 or month > 12:
            return error_response(
                "validation_error", "year harus 1-9999 dan month harus 1-12.", 400
            )

        handler = require_adapter(services, "list_agendas_month")
        if handler is None:
            return unavailable()
        data = handler(year, month)
        return jsonify({"data": data, "timezone": "Asia/Jakarta"})

    @blueprint.get("/api/v1/calendar/day")
    def calendar_day() -> ResponseReturnValue:
        date_value = request.args.get("date")
        if not date_value:
            return error_response("bad_request", "date wajib diisi.", 400)
        try:
            parsed_date = date.fromisoformat(date_value)
        except ValueError:
            return error_response(
                "bad_request", "date harus berformat YYYY-MM-DD.", 400
            )
        if parsed_date.isoformat() != date_value:
            return error_response(
                "bad_request", "date harus berformat YYYY-MM-DD.", 400
            )

        handler = require_adapter(services, "list_agendas_day")
        if handler is None:
            return unavailable()
        data = handler(date_value)
        return jsonify({"data": data, "timezone": "Asia/Jakarta"})

    @blueprint.post("/api/v1/agendas")
    def create_agenda() -> ResponseReturnValue:
        payload = require_json_object()
        if payload is None:
            return error_response("invalid_json", "Request JSON tidak valid.", 400)
        payload, validation_error = validate_agenda_payload(payload)
        if validation_error is not None:
            return validation_error

        handler = require_adapter(services, "create_agenda")
        if handler is None:
            return unavailable()
        try:
            agenda = handler(payload)
        except LookupError as exc:
            return error_response("not_found", str(exc), 404)
        except ValueError as exc:
            return error_response("validation_error", str(exc), 400)
        return success_response(agenda, 201)

    @blueprint.delete("/api/v1/agendas/<int:agenda_id>")
    def delete_agenda(agenda_id: int) -> ResponseReturnValue:
        handler = require_adapter(services, "delete_agenda")
        if handler is None:
            return unavailable()
        deleted = handler(agenda_id)
        if deleted is False:
            return error_response("not_found", "Agenda tidak ditemukan.", 404)
        return success_response({"deleted": True})

    return blueprint
