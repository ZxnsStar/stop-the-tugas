"""Endpoint push subscription dan cron reminder (Team B)."""

import hmac
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from app.services import reminder_service

reminder_bp = Blueprint("reminder", __name__, url_prefix="/api/reminders")


def _is_cron_authorized() -> bool:
    """Memeriksa header Authorization: Bearer <CRON_SECRET>."""
    secret = current_app.config.get("CRON_SECRET", "")
    if not secret:
        return False
    header = request.headers.get("Authorization", "")
    expected = f"Bearer {secret}"
    return hmac.compare_digest(header, expected)


@reminder_bp.get("/vapid-public-key")
def get_vapid_public_key():
    """Mengembalikan VAPID public key untuk pendaftaran di browser."""
    return jsonify({"public_key": current_app.config["VAPID_PUBLIC_KEY"]})


@reminder_bp.post("/subscribe")
def subscribe():
    """Menyimpan push subscription dari browser."""
    data: Any = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Payload JSON tidak valid"}), 400
    keys = data.get("keys")
    if not isinstance(keys, dict):
        keys = {}
    endpoint = data.get("endpoint")
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")

    if not all(isinstance(value, str) and value for value in (endpoint, p256dh, auth)):
        return jsonify(
            {"error": "endpoint, keys.p256dh, dan keys.auth wajib diisi"}
        ), 400

    operations = current_app.extensions.get("reminder_operations")
    if operations is None:
        return jsonify({"error": "Reminder operations are not configured"}), 503

    reminder_service.save_subscription(operations, endpoint, p256dh, auth)
    return jsonify({"message": "Notifikasi berhasil diaktifkan"}), 201


@reminder_bp.post("/unsubscribe")
def unsubscribe():
    """Menghapus push subscription berdasarkan endpoint."""
    data: Any = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Payload JSON tidak valid"}), 400
    endpoint = data.get("endpoint")

    if not isinstance(endpoint, str) or not endpoint:
        return jsonify({"error": "endpoint wajib diisi"}), 400

    operations = current_app.extensions.get("reminder_operations")
    if operations is None:
        return jsonify({"error": "Reminder operations are not configured"}), 503

    reminder_service.remove_subscription(operations, endpoint)
    return jsonify({"message": "Notifikasi dinonaktifkan"}), 200


@reminder_bp.get("/cron/dispatch")
def cron_dispatch():
    """Dipanggil Vercel Cron untuk mengirim reminder yang sudah jatuh tempo."""
    if not _is_cron_authorized():
        return jsonify({"error": "Unauthorized"}), 401

    operations = current_app.extensions.get("reminder_operations")
    if operations is None:
        return jsonify({"error": "Reminder operations are not configured"}), 503

    result = reminder_service.dispatch_due_reminders(operations)
    return jsonify(result), 200
