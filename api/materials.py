"""Material CRD API routes (Team D)."""

from __future__ import annotations

import io
import os
from typing import Any

from flask import Blueprint, request, send_file
from flask.typing import ResponseReturnValue
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import RequestEntityTooLarge

from app.services.object_storage import (
    ObjectStorageError,
    ObjectStorageNotConfiguredError,
)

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


def validate_pdf_upload() -> tuple[FileStorage | None, ResponseReturnValue | None]:
    if "file" not in request.files:
        return None, error_response("validation_error", "File PDF wajib dipilih.", 400)
    uploaded = request.files["file"]
    if not uploaded.filename:
        return None, error_response("validation_error", "File PDF wajib dipilih.", 400)
    if not uploaded.filename.lower().endswith(".pdf"):
        return None, error_response("invalid_pdf", "Ekstensi file harus .pdf.", 415)
    if uploaded.mimetype != "application/pdf":
        return None, error_response(
            "unsupported_media_type", "Content-Type file harus application/pdf.", 415
        )

    uploaded.stream.seek(0, os.SEEK_END)
    size = uploaded.stream.tell()
    uploaded.stream.seek(0)
    if size == 0:
        return None, error_response("invalid_pdf", "File PDF tidak boleh kosong.", 415)
    if size > MAX_PDF_SIZE:
        return None, error_response(
            "file_too_large", "Ukuran file melebihi 10 MiB.", 413
        )

    header = uploaded.stream.read(5)
    uploaded.stream.seek(0)
    if header != b"%PDF-":
        return None, error_response(
            "invalid_pdf", "Header file bukan PDF yang valid.", 415
        )
    return uploaded, None


def create_blueprint(services: Any) -> Blueprint:
    blueprint = Blueprint("api_materials", __name__)

    @blueprint.errorhandler(RequestEntityTooLarge)
    def file_too_large(_error: RequestEntityTooLarge) -> ResponseReturnValue:
        return error_response("file_too_large", "Ukuran file melebihi 10 MiB.", 413)

    @blueprint.get("/api/v1/materials")
    def list_materials() -> ResponseReturnValue:
        course_id = request.args.get("course_id")
        if course_id is not None:
            try:
                parsed_course_id = int(course_id)
            except ValueError:
                return error_response(
                    "bad_request", "course_id harus berupa integer.", 400
                )
            if parsed_course_id < 1:
                return error_response(
                    "validation_error", "course_id harus integer positif.", 400
                )
        else:
            parsed_course_id = None

        handler = require_adapter(services, "list_materials")
        if handler is None:
            return unavailable()
        data = handler(parsed_course_id)
        return success_response(data)

    @blueprint.post("/api/v1/materials")
    def upload_material() -> ResponseReturnValue:
        course_id = request.form.get("course_id")
        title = request.form.get("title")
        creator = request.form.get("creator")
        if not isinstance(course_id, str) or not course_id.strip():
            return error_response("validation_error", "course_id wajib diisi.", 400)
        try:
            parsed_course_id = int(course_id)
        except ValueError:
            return error_response("bad_request", "course_id harus berupa integer.", 400)
        if parsed_course_id < 1:
            return error_response(
                "validation_error", "course_id harus integer positif.", 400
            )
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
                course_id=parsed_course_id,
                title=title.strip(),
                creator=creator.strip(),
                file=uploaded,
            )
        except LookupError as exc:
            return error_response("not_found", str(exc), 404)
        except ValueError as exc:
            return error_response("validation_error", str(exc), 400)
        except (ObjectStorageError, ObjectStorageNotConfiguredError):
            return unavailable()
        return success_response(data, 201)

    @blueprint.get("/api/v1/materials/<int:material_id>")
    def get_material(material_id: int) -> ResponseReturnValue:
        handler = require_adapter(services, "get_material")
        if handler is None:
            return unavailable()
        data = handler(material_id)
        if data is None:
            return error_response("not_found", "Materi tidak ditemukan.", 404)
        return success_response(data)

    @blueprint.get("/api/v1/materials/<int:material_id>/file")
    def get_material_file(material_id: int) -> ResponseReturnValue:
        handler = require_adapter(services, "get_material_file")
        if handler is None:
            return unavailable()
        try:
            material_file = handler(material_id)
        except LookupError as exc:
            return error_response("not_found", str(exc), 404)
        except (ObjectStorageError, ObjectStorageNotConfiguredError):
            return unavailable()
        if material_file is None:
            return error_response("not_found", "Materi tidak ditemukan.", 404)
        content, filename = material_file
        return send_file(
            io.BytesIO(content),
            mimetype="application/pdf",
            as_attachment=request.args.get("download") == "1",
            download_name=filename,
        )

    @blueprint.delete("/api/v1/materials/<int:material_id>")
    def delete_material(material_id: int) -> ResponseReturnValue:
        handler = require_adapter(services, "delete_material")
        if handler is None:
            return unavailable()
        try:
            deleted = handler(material_id)
        except (ObjectStorageError, ObjectStorageNotConfiguredError):
            return unavailable()
        if deleted is False:
            return error_response("not_found", "Materi tidak ditemukan.", 404)
        return success_response({"deleted": True})

    return blueprint
