"""Endpoint kalender dan agenda TUGAS/KULIAH (Team C)."""

from datetime import date
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from app.services import calendar_service

calendar_bp = Blueprint("calendar", __name__, url_prefix="/api/calendar")

AGENDA_TYPES = {"TUGAS", "KULIAH"}
EMPTY_DATE_MESSAGE = "Tidak ada tugas atau jadwal kuliah pada tanggal ini"


@calendar_bp.get("/month")
def get_month():
    """Mengembalikan tanggal-tanggal yang memiliki agenda pada bulan tertentu."""
    try:
        year = int(request.args.get("year", ""))
        month = int(request.args.get("month", ""))
    except ValueError:
        return jsonify({"error": "year dan month harus berupa angka"}), 400

    if not 1 <= month <= 12:
        return jsonify({"error": "month harus antara 1 dan 12"}), 400

    if not 1 <= year <= 9999:
        return jsonify({"error": "year harus berada antara 1 dan 9999"}), 400

    repository = current_app.extensions.get("calendar_repository")
    if repository is None:
        return jsonify({"error": "Calendar repository is not configured"}), 503

    try:
        marked_dates = calendar_service.get_marked_dates(repository, year, month)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"year": year, "month": month, "dates": marked_dates}), 200


@calendar_bp.get("/day")
def get_day():
    """Mengembalikan daftar agenda pada satu tanggal (WIB)."""
    try:
        target = date.fromisoformat(request.args.get("date", ""))
    except ValueError:
        return jsonify({"error": "date harus berformat YYYY-MM-DD"}), 400

    repository = current_app.extensions.get("calendar_repository")
    if repository is None:
        return jsonify({"error": "Calendar repository is not configured"}), 503

    agendas = calendar_service.get_agendas_by_date(repository, target)
    if not agendas:
        return jsonify(
            {"date": target.isoformat(), "agendas": [], "message": EMPTY_DATE_MESSAGE}
        ), 200

    return jsonify({"date": target.isoformat(), "agendas": agendas}), 200


@calendar_bp.post("/agendas")
def create_agenda():
    """Membuat agenda baru (TUGAS atau KULIAH)."""
    payload: Any = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Payload JSON tidak valid"}), 400
    data: dict[str, Any] = payload

    if not data.get("title") or not data.get("start_at"):
        return jsonify({"error": "title dan start_at wajib diisi"}), 400
    if data.get("type") not in AGENDA_TYPES:
        return jsonify({"error": "type harus TUGAS atau KULIAH"}), 400

    repository = current_app.extensions.get("calendar_repository")
    reminder_repository = current_app.extensions.get("reminder_repository")
    if repository is None or reminder_repository is None:
        return (
            jsonify({"error": "Calendar and reminder repositories are not configured"}),
            503,
        )

    try:
        agenda = calendar_service.create_agenda(repository, reminder_repository, data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(agenda), 201


@calendar_bp.delete("/agendas/<int:agenda_id>")
def delete_agenda(agenda_id: int):
    """Menghapus agenda beserta reminder yang masih pending."""
    repository = current_app.extensions.get("calendar_repository")
    reminder_repository = current_app.extensions.get("reminder_repository")
    if repository is None or reminder_repository is None:
        return (
            jsonify({"error": "Calendar and reminder repositories are not configured"}),
            503,
        )

    deleted = calendar_service.delete_agenda(
        repository, reminder_repository, str(agenda_id)
    )
    if not deleted:
        return jsonify({"error": "Agenda tidak ditemukan"}), 404

    return jsonify({"message": "Agenda berhasil dihapus"}), 200
