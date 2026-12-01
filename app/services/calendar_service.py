"""Validation and calendar grouping for TUGAS and KULIAH agendas."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Literal, Protocol, cast

from app.services.time_service import format_datetime, parse_datetime, to_wib

if TYPE_CHECKING:
    from app.services.reminder_service import ReminderRepository

AgendaKind = Literal["TUGAS", "KULIAH"]


class AgendaValidationError(ValueError):
    """Raised when an agenda is incomplete or has an invalid time range."""


@dataclass(frozen=True, slots=True)
class Agenda:
    """Validated agenda data used by the service layer."""

    id: str
    title: str
    kind: AgendaKind
    start_at: datetime
    end_at: datetime | None = None
    description: str | None = None
    class_loc: str | None = None


class CalendarRepository(Protocol):
    """Persistence boundary used by calendar routes."""

    def list_agendas(self) -> Sequence[Agenda]:
        """Return agenda records used by calendar views."""

    def create_agenda(self, agenda: Agenda) -> Agenda:
        """Persist a validated agenda and return it with its assigned ID."""

    def delete_agenda(self, agenda_id: str) -> bool:
        """Delete an agenda and cascade its pending reminders."""


def validate_agenda(agenda: Agenda) -> Agenda:
    """Validate agenda fields and normalize its datetimes to WIB."""
    if not agenda.id.strip():
        raise AgendaValidationError("Agenda ID is required.")
    if not agenda.title.strip():
        raise AgendaValidationError("Agenda title is required.")
    if agenda.kind not in ("TUGAS", "KULIAH"):
        raise AgendaValidationError("Agenda kind must be TUGAS or KULIAH.")
    if agenda.kind == "KULIAH" and not (agenda.class_loc or "").strip():
        raise AgendaValidationError("Class location is required for KULIAH.")

    start_at = to_wib(agenda.start_at)
    end_at = to_wib(agenda.end_at) if agenda.end_at is not None else None
    if end_at is not None and end_at < start_at:
        raise AgendaValidationError(
            "Agenda end time must not be before its start time."
        )

    return replace(agenda, start_at=start_at, end_at=end_at)


def agendas_for_day(agendas: list[Agenda], selected_date: date) -> list[Agenda]:
    """Return agendas starting on a selected WIB date in chronological order."""
    matching = [
        agenda for agenda in agendas if to_wib(agenda.start_at).date() == selected_date
    ]
    return sorted(matching, key=lambda agenda: to_wib(agenda.start_at))


def group_agendas_by_day(
    agendas: list[Agenda], year: int, month: int
) -> dict[date, list[Agenda]]:
    """Group agendas by their WIB start date for a calendar month."""
    first_day = date(year, month, 1)
    grouped: dict[date, list[Agenda]] = {}
    for agenda in agendas:
        local_start = to_wib(agenda.start_at)
        agenda_date = local_start.date()
        if agenda_date.year == first_day.year and agenda_date.month == first_day.month:
            grouped.setdefault(agenda_date, []).append(agenda)

    for day_agendas in grouped.values():
        day_agendas.sort(key=lambda agenda: to_wib(agenda.start_at))
    return grouped


def monthly_agenda_days(agendas: list[Agenda], year: int, month: int) -> set[date]:
    """Return WIB dates in a month that contain at least one agenda."""
    return set(group_agendas_by_day(agendas, year, month))


def empty_date_message(agendas: list[Agenda], selected_date: date) -> str | None:
    """Return the standard empty-date message when no agenda exists that day."""
    if agendas_for_day(agendas, selected_date):
        return None
    return "Tidak ada tugas atau jadwal kuliah pada tanggal ini"


def normalize_agenda_kind(value: str) -> AgendaKind:
    """Validate and normalize an agenda kind."""
    normalized = value.strip().upper()
    if normalized not in ("TUGAS", "KULIAH"):
        raise AgendaValidationError("Agenda kind must be TUGAS or KULIAH.")
    return cast(AgendaKind, normalized)


def get_marked_dates(
    repository: CalendarRepository, year: int, month: int
) -> list[str]:
    """Return ISO dates containing agendas for a calendar month."""
    agendas = list(repository.list_agendas())
    return sorted(day.isoformat() for day in monthly_agenda_days(agendas, year, month))


def _agenda_to_dict(agenda: Agenda) -> dict[str, str | None]:
    return {
        "id": agenda.id,
        "title": agenda.title,
        "type": agenda.kind,
        "start_at": format_datetime(agenda.start_at),
        "end_at": format_datetime(agenda.end_at) if agenda.end_at else None,
        "description": agenda.description,
        "class_loc": agenda.class_loc,
    }


def get_agendas_by_date(
    repository: CalendarRepository, selected_date: date
) -> list[dict[str, str | None]]:
    """Return serialized agendas starting on a selected WIB date."""
    agendas = agendas_for_day(list(repository.list_agendas()), selected_date)
    return [_agenda_to_dict(agenda) for agenda in agendas]


def create_agenda(
    repository: CalendarRepository,
    reminder_repository: ReminderRepository,
    data: Mapping[str, object],
) -> dict[str, str | None]:
    """Validate, persist, and schedule an agenda received from a route."""
    title = data.get("title")
    kind = data.get("type")
    start_at = data.get("start_at")
    end_at = data.get("end_at")
    description = data.get("description")
    class_loc = data.get("class_loc")
    if not isinstance(title, str) or not title.strip():
        raise AgendaValidationError("Agenda title is required.")
    if not isinstance(kind, str):
        raise AgendaValidationError("Agenda kind must be TUGAS or KULIAH.")
    if not isinstance(start_at, (str, datetime)):
        raise AgendaValidationError("Agenda start time is required.")
    if end_at is not None and not isinstance(end_at, (str, datetime)):
        raise AgendaValidationError("Agenda end time must be a valid datetime.")
    if description is not None and not isinstance(description, str):
        raise AgendaValidationError("Agenda description must be text.")
    if class_loc is not None and not isinstance(class_loc, str):
        raise AgendaValidationError("Class location must be text.")

    agenda = validate_agenda(
        Agenda(
            id="pending",
            title=title.strip(),
            kind=normalize_agenda_kind(kind),
            start_at=parse_datetime(start_at),
            end_at=parse_datetime(end_at) if end_at is not None else None,
            description=description,
            class_loc=class_loc,
        )
    )
    created_agenda = repository.create_agenda(agenda)
    from app.services.reminder_service import sync_agenda_reminders

    sync_agenda_reminders(
        reminder_repository,
        created_agenda.id,
        created_agenda.kind,
        created_agenda.start_at,
    )
    return _agenda_to_dict(created_agenda)


def delete_agenda(
    repository: CalendarRepository,
    reminder_repository: ReminderRepository,
    agenda_id: str,
) -> bool:
    """Delete an agenda and cancel its pending reminders."""
    deleted = repository.delete_agenda(agenda_id)
    if deleted:
        from app.services.reminder_service import cancel_agenda_reminders

        cancel_agenda_reminders(reminder_repository, agenda_id)
    return deleted
