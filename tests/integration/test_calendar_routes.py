"""Calendar route tests using injected in-memory service boundaries."""

from datetime import datetime
from unittest.mock import MagicMock

from app.services import reminder_service
from app.services.calendar_service import Agenda
from app.services.time_service import WIB


class FakeCalendarRepository:
    def __init__(self) -> None:
        self.agendas = [
            Agenda(
                id="1",
                title="Lab",
                kind="KULIAH",
                start_at=datetime(2030, 5, 20, 10, tzinfo=WIB),
                class_loc="R-1",
            )
        ]
        self.deleted: list[str] = []

    def list_agendas(self) -> list[Agenda]:
        return list(self.agendas)

    def create_agenda(self, agenda: Agenda) -> Agenda:
        created = Agenda(
            id="2",
            title=agenda.title,
            kind=agenda.kind,
            start_at=agenda.start_at,
            end_at=agenda.end_at,
            description=agenda.description,
            class_loc=agenda.class_loc,
        )
        self.agendas.append(created)
        return created

    def delete_agenda(self, agenda_id: str) -> bool:
        self.deleted.append(agenda_id)
        existing = [agenda for agenda in self.agendas if agenda.id == agenda_id]
        self.agendas = [agenda for agenda in self.agendas if agenda.id != agenda_id]
        return bool(existing)


class FakeReminderRepository:
    def __init__(self) -> None:
        self.replaced: tuple[str, list[object]] | None = None
        self.cancelled: list[str] = []

    def replace_pending_reminders(self, agenda_id: str, reminders) -> None:
        self.replaced = agenda_id, list(reminders)

    def cancel_pending_reminders(self, agenda_id: str) -> None:
        self.cancelled.append(agenda_id)

    def claim_due_reminders(self, *, now, limit):
        return []


def _configure_repositories(
    app,
) -> tuple[FakeCalendarRepository, FakeReminderRepository]:
    calendar_repository = FakeCalendarRepository()
    reminder_repository = FakeReminderRepository()
    app.extensions["calendar_repository"] = calendar_repository
    app.extensions["reminder_repository"] = reminder_repository
    return calendar_repository, reminder_repository


def test_month_and_day_routes_use_calendar_service(client, app):
    _configure_repositories(app)

    month = client.get("/api/calendar/month?year=2030&month=5")
    day = client.get("/api/calendar/day?date=2030-05-20")

    assert month.status_code == 200
    assert month.get_json()["dates"] == ["2030-05-20"]
    assert day.status_code == 200
    assert day.get_json()["agendas"][0]["type"] == "KULIAH"
    assert day.get_json()["agendas"][0]["start_at"] == "2030-05-20T10:00:00+07:00"


def test_create_agenda_schedules_reminders(client, app):
    calendar_repository, reminder_repository = _configure_repositories(app)

    response = client.post(
        "/api/calendar/agendas",
        json={
            "title": "Project",
            "type": "TUGAS",
            "start_at": "2030-05-21T10:00:00",
        },
    )

    assert response.status_code == 201
    assert response.get_json()["id"] == "2"
    assert len(calendar_repository.agendas) == 2
    assert reminder_repository.replaced is not None
    assert reminder_repository.replaced[0] == "2"


def test_create_kuliah_requires_location(client, app):
    _configure_repositories(app)

    response = client.post(
        "/api/calendar/agendas",
        json={
            "title": "Lecture",
            "type": "KULIAH",
            "start_at": "2030-05-21T10:00:00",
        },
    )

    assert response.status_code == 400
    assert "location" in response.get_json()["error"].lower()


def test_delete_agenda_cancels_pending_reminders(client, app):
    calendar_repository, reminder_repository = _configure_repositories(app)

    response = client.delete("/api/calendar/agendas/1")

    assert response.status_code == 200
    assert calendar_repository.deleted == ["1"]
    assert reminder_repository.cancelled == ["1"]


def test_calendar_routes_report_missing_repositories(client):
    response = client.get("/api/calendar/month?year=2030&month=5")

    assert response.status_code == 503


def test_cron_without_authorization_returns_401(client, monkeypatch):
    dispatch = MagicMock()
    monkeypatch.setattr(
        reminder_service, "dispatch_due_reminders", dispatch, raising=False
    )

    response = client.get("/api/reminders/cron/dispatch")

    assert response.status_code == 401
    dispatch.assert_not_called()


def test_cron_with_wrong_secret_returns_401(client):
    response = client.get(
        "/api/reminders/cron/dispatch", headers={"Authorization": "Bearer salah"}
    )

    assert response.status_code == 401


def test_cron_rejected_when_secret_not_configured(app, client):
    app.config["CRON_SECRET"] = ""

    response = client.get(
        "/api/reminders/cron/dispatch", headers={"Authorization": "Bearer "}
    )

    assert response.status_code == 401


def test_cron_with_valid_secret_dispatches(client, app, monkeypatch):
    dispatch = MagicMock(return_value={"sent": 2})
    monkeypatch.setattr(
        reminder_service, "dispatch_due_reminders", dispatch, raising=False
    )
    operations = object()
    app.extensions["reminder_operations"] = operations

    response = client.get(
        "/api/reminders/cron/dispatch",
        headers={"Authorization": "Bearer test-secret"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"sent": 2}
    dispatch.assert_called_once_with(operations)
