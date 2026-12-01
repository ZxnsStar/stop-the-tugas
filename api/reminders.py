"""Reminder and Web Push API routes (Team B)."""

from __future__ import annotations

import os
from typing import Any

from flask import Blueprint, request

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


def create_blueprint(services: Any) -> Blueprint:
    blueprint = Blueprint("reminders", __name__)

    @blueprint.get("/api/v1/reminders/vapid-public-key")
    def vapid_public_key():
        public_key = os.getenv("VAPID_PUBLIC_KEY")
        if not public_key:
            return unavailable()
        return success_response({"public_key": public_key})

    @blueprint.put("/api/v1/reminders/subscriptions")
    def save_subscription():
        payload = require_json_object()
        if payload is None:
            return error_response("invalid_json", "Request JSON tidak valid.", 400)

        endpoint = payload.get("endpoint")
        keys = payload.get("keys")
        if not isinstance(endpoint, str) or not endpoint.strip():
            return error_response("validation_error", "endpoint wajib diisi.", 400)
        if not isinstance(keys, dict):
            return error_response("validation_error", "keys wajib diisi.", 400)
        if not isinstance(keys.get("p256dh"), str) or not keys["p256dh"]:
            return error_response("validation_error", "keys.p256dh wajib diisi.", 400)
        if not isinstance(keys.get("auth"), str) or not keys["auth"]:
            return error_response("validation_error", "keys.auth wajib diisi.", 400)

        handler = require_adapter(services, "save_subscription")
        if handler is None:
            return unavailable()
        result = handler(payload)
        saved_endpoint = result.get("endpoint", endpoint) if isinstance(result, dict) else endpoint
        return success_response({"endpoint": saved_endpoint})

    @blueprint.delete("/api/v1/reminders/subscriptions")
    def delete_subscription():
        payload = require_json_object()
        if payload is None:
            return error_response("invalid_json", "Request JSON tidak valid.", 400)
        endpoint = payload.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint.strip():
            return error_response("validation_error", "endpoint wajib diisi.", 400)

        handler = require_adapter(services, "delete_subscription")
        if handler is None:
            return unavailable()
        handler(endpoint)
        return success_response({"deleted": True})

    @blueprint.post("/api/v1/reminders/dispatch")
    def dispatch_reminders():
        authorization = request.headers.get("Authorization", "")
        cron_secret = os.getenv("CRON_SECRET")
        if not cron_secret or authorization != f"Bearer {cron_secret}":
            return error_response("unauthorized", "Token cron tidak valid.", 401)

        handler = require_adapter(services, "dispatch_reminders")
        if handler is None:
            return unavailable()
        result = handler()
        if not isinstance(result, dict):
            result = {"sent": 0, "failed": 0}
        return success_response(result)

    return blueprint
