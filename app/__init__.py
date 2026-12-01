"""Inisialisasi dan konfigurasi aplikasi Flask Stop The Tugas."""

import os
from typing import Any
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

WIB = ZoneInfo("Asia/Jakarta")
MAX_PDF_SIZE_BYTES = 10485760  # 10 MB


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Membuat dan mengonfigurasi instance Flask (application factory).

    Args:
        test_config: Konfigurasi opsional yang menimpa default (untuk pytest).

    Returns:
        Instance Flask dengan semua blueprint terdaftar.
    """
    app = Flask(__name__)

    app.config.from_mapping(
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
        S3_ENDPOINT_URL=os.environ.get("S3_ENDPOINT_URL", ""),
        S3_BUCKET=os.environ.get("S3_BUCKET", ""),
        S3_REGION=os.environ.get("S3_REGION", "us-east-1"),
        S3_ACCESS_KEY_ID=os.environ.get("S3_ACCESS_KEY_ID", ""),
        S3_SECRET_ACCESS_KEY=os.environ.get("S3_SECRET_ACCESS_KEY", ""),
        S3_ADDRESSING_STYLE=os.environ.get("S3_ADDRESSING_STYLE", "path"),
        VAPID_PUBLIC_KEY=os.environ.get("VAPID_PUBLIC_KEY", ""),
        VAPID_PRIVATE_KEY=os.environ.get("VAPID_PRIVATE_KEY", ""),
        VAPID_CLAIM_EMAIL=os.environ.get("VAPID_CLAIM_EMAIL", ""),
        CRON_SECRET=os.environ.get("CRON_SECRET", ""),
        API_HOST=os.environ.get("API_HOST", "127.0.0.1"),
        API_PORT=int(os.environ.get("API_PORT", "5000")),
        API_DEBUG=os.environ.get("API_DEBUG", "false").lower() == "true",
        API_SERVICES=None,
        TIMEZONE="Asia/Jakarta",
        MAX_PDF_SIZE_BYTES=MAX_PDF_SIZE_BYTES,
        # Beri ruang ekstra untuk overhead multipart agar validasi 10 MB
        # di service bisa mengembalikan pesan error yang jelas.
        MAX_CONTENT_LENGTH=MAX_PDF_SIZE_BYTES + 1024 * 1024,
    )

    if test_config is not None:
        app.config.update(test_config)

    @app.get("/pengingat")
    def reminder_page():
        """Merender halaman frontend Pengingat."""
        return render_template("reminder.html")
    from app.routes.calendar import calendar_bp
    from app.routes.materials import materials_bp
    from app.routes.pages import pages_bp
    from app.routes.reminder import reminder_bp

    app.register_blueprint(reminder_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(materials_bp)
    app.register_blueprint(pages_bp)

    api_services = app.config.get("API_SERVICES")
    if api_services is None and app.config["DATABASE_URL"]:
        from app.services.api_adapters import PostgresApiServices
        from app.services.object_storage import S3ObjectStorage

        object_storage = app.config.get("OBJECT_STORAGE")
        if "OBJECT_STORAGE" not in app.config:
            object_storage = S3ObjectStorage.from_config(app.config)
        api_services = PostgresApiServices(
            app.config["DATABASE_URL"], object_storage=object_storage
        )

    from api.calendar import create_blueprint as create_api_calendar_blueprint
    from api.courses import create_blueprint as create_api_courses_blueprint
    from api.materials import create_blueprint as create_api_materials_blueprint
    from api.reminders import create_blueprint as create_api_reminders_blueprint

    app.register_blueprint(create_api_courses_blueprint(api_services))
    app.register_blueprint(create_api_calendar_blueprint(api_services))
    app.register_blueprint(create_api_materials_blueprint(api_services))
    app.register_blueprint(create_api_reminders_blueprint(api_services))

    @app.errorhandler(404)
    @app.errorhandler(405)
    def handle_api_route_errors(error: HTTPException):
        if not request.path.startswith("/api/v1/"):
            return error
        if error.code == 404:
            return jsonify(
                {"error": {"code": "not_found", "message": "Endpoint not found."}}
            ), 404
        response = jsonify(
            {
                "error": {
                    "code": "method_not_allowed",
                    "message": "HTTP method is not allowed for this endpoint.",
                }
            }
        )
        response.status_code = 405
        response.headers["Allow"] = error.get_response().headers.get("Allow", "")
        return response

    return app
