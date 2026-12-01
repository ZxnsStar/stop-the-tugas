"""Material CRD API routes (Team D)."""

from __future__ import annotations

import os
from typing import Any

from flask import Blueprint, request

try:
    from .common import (
        error_response,
        require_adapter,
        success_response,
        unavailable,
    )
except ImportError:
    from common import (
        error_response,
        require_adapter,
        success_response,
        unavailable,
    )


MAX_PDF_SIZE = 10485760


def validate_pdf_upload():
    if "file" not in request.files:
        return None, error_response("validation_error", "File PDF wajib dipilih.", 400)
    uploaded = request.files["file"]
    if not uploaded.filename:
        return None, error_response("validation_error", "File PDF wajib dipilih.", 400)
    if not uploaded.filename.lower().endswith(".pdf"):
        return None, error_response("invalid_pdf", "Ekstensi file harus .pdf.", 415)
    if uploaded.mimetype != "application/pdf":
        return None, error_response("unsupported_media_type", "Content-Type file harus application/pdf.", 415)

    uploaded.stream.seek(0, os.SEEK_END)
    size = uploaded.stream.tell()
    uploaded.stream.seek(0)
    if size == 0:
        return None, error_response("invalid_pdf", "File PDF tidak boleh kosong.", 415)
    if size > MAX_PDF_SIZE:
        return None, error_response("file_too_large", "Ukuran file melebihi 10 MiB.", 413)

    header = uploaded.stream.read(5)
    uploaded.stream.seek(0)
    if header != b"%PDF-":
        return None, error_response("invalid_pdf", "Header file bukan PDF yang valid.", 415)
    return uploaded, None


def create_blueprint(services: Any) -> Blueprint:
    blueprint = Blueprint("materials", __name__)

    @blueprint.get("/api/v1/materials")
    def list_materials():
        handler = require_adapter(services, "list_materials")
        if handler is None:
            return unavailable()
        data = handler(request.args.get("course_label"))
        return success_response(data)

    @blueprint.post("/api/v1/materials")
    def upload_material():
        course_label = request.form.get("course_label")
        title = request.form.get("title")
        creator = request.form.get("creator")
        if not isinstance(course_label, str) or not course_label.strip():
            return error_response("validation_error", "course_label wajib diisi.", 400)
        if not isinstance(title, str) or not title.strip():
            return error_response("validation_error", "title wajib diisi.", 400)
        if not isinstance(creator, str) or not creator.strip():
            return error_response("validation_error", "creator wajib diisi.", 400)

        uploaded, upload_error = validate_pdf_upload()
        if upload_error is not None:
            return upload_error

        handler = require_adapter(services, "upload_material")
        if handler is None:
            return unavailable()
        try:
            data = handler(
                course_label=course_label,
                title=title,
                creator=creator,
                file=uploaded,
            )
        except ValueError as exc:
            return error_response("validation_error", str(exc), 400)
        return success_response(data, 201)

    @blueprint.get("/api/v1/materials/<material_id>")
    def get_material(material_id: str):
        handler = require_adapter(services, "get_material")
        if handler is None:
            return unavailable()
        data = handler(material_id)
        if data is None:
            return error_response("not_found", "Materi tidak ditemukan.", 404)
        return success_response(data)

    @blueprint.delete("/api/v1/materials/<material_id>")
    def delete_material(material_id: str):
        handler = require_adapter(services, "delete_material")
        if handler is None:
            return unavailable()
        deleted = handler(material_id)
        if deleted is False:
            return error_response("not_found", "Materi tidak ditemukan.", 404)
        return success_response({"deleted": True})

    return blueprint
