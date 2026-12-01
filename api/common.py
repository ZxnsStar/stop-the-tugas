"""Shared Flask response and adapter helpers for the API entrypoints."""

from __future__ import annotations

from typing import Any

from flask import jsonify, request


def error_response(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def success_response(data: Any, status: int = 200):
    return jsonify({"data": data}), status


def require_adapter(services: Any, operation: str):
    if services is None or not hasattr(services, operation):
        return None
    return getattr(services, operation)


def unavailable():
    return error_response(
        "service_unavailable",
        "Integrasi backend, Web Push, atau storage belum tersedia.",
        503,
    )


def require_json_object() -> dict[str, Any] | None:
    if not request.is_json:
        return None
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    return payload
