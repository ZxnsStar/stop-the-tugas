"""Reminder and Web Push API routes (Team B)."""

from __future__ import annotations

import hmac
from typing import Any

from flask import Blueprint, current_app, request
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


def create_blueprint(services: Any) -> Blueprint:
    blueprint = Blueprint("api_reminders", __name__)

    @blueprint.get("/api/v1/reminders/vapid-public-key")
    def vapid_public_key() -> ResponseReturnValue:
        public_key = current_app.config.get("VAPID_PUBLIC_KEY")
        if not public_key:
            return unavailable()
        return success_response({"public_key": public_key})

    @blueprint.put("/api/v1/reminders/subscriptions")
    def save_subscription() -> ResponseReturnValue:
        payload = require_json_object()
        if payload is None:
            return error_response("invalid_json", "Request JSON tidak valid.", 400)

        endpoint = payload.get("endpoint")
        keys = payload.get("keys")
        if not isinstance(endpoint, str) or not endpoint.strip():
            return error_response("validation_error", "endpoint wajib diisi.", 400)
        endpoint = endpoint.strip()
        p256dh = payload.get("p256dh")
        auth = payload.get("auth")
        if isinstance(keys, dict):
            p256dh = p256dh or keys.get("p256dh")
            auth = auth or keys.get("auth")
        if not isinstance(p256dh, str) or not p256dh:
            return error_response("validation_error", "p256dh wajib diisi.", 400)
        if not isinstance(auth, str) or not auth:
            return error_response("validation_error", "auth wajib diisi.", 400)

        handler = require_adapter(services, "save_subscription")
        if handler is None:
            return unavailable()
        result = handler({"endpoint": endpoint, "p256dh": p256dh, "auth": auth})
        response_fields = ("subscription_id", "endpoint", "created_at")
        if not isinstance(result, dict) or not set(response_fields) <= result.keys():
            raise TypeError(
                "save_subscription must return subscription_id, endpoint, and created_at."
            )
        return success_response(
            {field: result[field] for field in response_fields}, 201
        )

    @blueprint.delete("/api/v1/reminders/subscriptions")
    def delete_subscription() -> ResponseReturnValue:
        payload = require_json_object()
        if payload is None:
            return error_response("invalid_json", "Request JSON tidak valid.", 400)
        endpoint = payload.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint.strip():
            return error_response("validation_error", "endpoint wajib diisi.", 400)
        endpoint = endpoint.strip()

        handler = require_adapter(services, "delete_subscription")
        if handler is None:
            return unavailable()
        handler(endpoint)
        return success_response({"deleted": True})

    @blueprint.post("/api/v1/reminders/dispatch")
    def dispatch_reminders() -> ResponseReturnValue:
        authorization = request.headers.get("Authorization", "")
        cron_secret = current_app.config.get("CRON_SECRET")
        expected = f"Bearer {cron_secret}" if cron_secret else ""
        if not cron_secret or not hmac.compare_digest(authorization, expected):
            return error_response("unauthorized", "Token cron tidak valid.", 401)

        handler = require_adapter(services, "dispatch_reminders")
        if handler is None:
            return unavailable()
        result = handler()
        if not isinstance(result, dict):
            raise TypeError("dispatch_reminders must return a summary object.")
        for field in ("claimed", "sent", "failed"):
            count = result.get(field)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError(
                    f"dispatch_reminders returned an invalid {field} count."
                )
        return success_response(
            {field: result[field] for field in ("claimed", "sent", "failed")}
        )

    return blueprint
