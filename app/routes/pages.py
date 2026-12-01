"""Server-rendered page routes."""

from flask import Blueprint, Response, redirect, render_template, url_for

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def index() -> Response:
    """Redirect the default entry point to the reminder page."""
    return redirect(url_for("pages.reminder_page"))


@pages_bp.get("/pengingat")
def reminder_page() -> str:
    """Render the frontend Pengingat page."""
    return render_template("reminder.html")


@pages_bp.get("/kalender")
@pages_bp.get("/kalender.html")
def kalender() -> str:
    """Render the calendar page."""
    return render_template("kalender.html")
