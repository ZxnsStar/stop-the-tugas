"""Test route reminder. Service di-mock, tanpa database."""

from unittest.mock import MagicMock

from app.services import reminder_service

VALID_SUBSCRIPTION_PAYLOAD = {
    "endpoint": "https://push.example/subscription",
    "p256dh": "CLIENT_PUBLIC_KEY",
    "auth": "CLIENT_AUTH_SECRET",
}


def test_get_vapid_public_key_returns_200(client, monkeypatch):
    get_key = MagicMock(return_value="BASE64URL_VAPID_PUBLIC_KEY")
    monkeypatch.setattr(reminder_service, "get_vapid_public_key", get_key, raising=False)

    response = client.get("/api/v1/reminders/vapid-public-key")

    assert response.status_code == 200
    assert response.get_json() == {
        "data": {"public_key": "BASE64URL_VAPID_PUBLIC_KEY"}
    }
    get_key.assert_called_once_with()


def test_put_subscription_returns_201(client, monkeypatch):
    saved_record = {
        "subscription_id": 1,
        "endpoint": "https://push.example/subscription",
        "created_at": "2026-11-29T14:00:00+07:00",
    }
    save = MagicMock(return_value=saved_record)
    monkeypatch.setattr(reminder_service, "save_subscription", save, raising=False)

    response = client.put(
        "/api/v1/reminders/subscriptions",
        json=VALID_SUBSCRIPTION_PAYLOAD,
    )

    assert response.status_code == 201
    assert response.get_json() == {"data": saved_record}
    save.assert_called_once_with(
        "https://push.example/subscription",
        "CLIENT_PUBLIC_KEY",
        "CLIENT_AUTH_SECRET",
    )


def test_put_subscription_missing_fields_returns_400(client, monkeypatch):
    save = MagicMock()
    monkeypatch.setattr(reminder_service, "save_subscription", save, raising=False)

    response = client.put(
        "/api/v1/reminders/subscriptions",
        json={
            "endpoint": "https://push.example/subscription",
            "p256dh": "CLIENT_PUBLIC_KEY",
        },
    )

    assert response.status_code == 400
    save.assert_not_called()


def test_put_subscription_without_json_returns_400(client, monkeypatch):
    save = MagicMock()
    monkeypatch.setattr(reminder_service, "save_subscription", save, raising=False)

    response = client.put("/api/v1/reminders/subscriptions")

    assert response.status_code == 400
    save.assert_not_called()


def test_delete_subscription_returns_200(client, monkeypatch):
    remove = MagicMock(return_value=True)
    monkeypatch.setattr(reminder_service, "remove_subscription", remove, raising=False)

    response = client.delete(
        "/api/v1/reminders/subscriptions",
        json={"endpoint": "https://push.example/subscription"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"data": {"deleted": True}}
    remove.assert_called_once_with("https://push.example/subscription")


def test_delete_subscription_missing_endpoint_returns_400(client, monkeypatch):
    remove = MagicMock()
    monkeypatch.setattr(reminder_service, "remove_subscription", remove, raising=False)

    response = client.delete("/api/v1/reminders/subscriptions", json={})

    assert response.status_code == 400
    remove.assert_not_called()


def test_dispatch_without_authorization_returns_401(client, monkeypatch):
    dispatch = MagicMock()
    monkeypatch.setattr(
        reminder_service,
        "dispatch_due_reminders",
        dispatch,
        raising=False,
    )

    response = client.post("/api/v1/reminders/dispatch")

    assert response.status_code == 401
    dispatch.assert_not_called()


def test_dispatch_with_invalid_token_returns_401(client, monkeypatch):
    dispatch = MagicMock()
    monkeypatch.setattr(
        reminder_service,
        "dispatch_due_reminders",
        dispatch,
        raising=False,
    )

    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer token-salah"},
    )

    assert response.status_code == 401
    dispatch.assert_not_called()


def test_dispatch_when_cron_secret_unset_returns_401(app, client, monkeypatch):
    app.config["CRON_SECRET"] = ""
    dispatch = MagicMock()
    monkeypatch.setattr(
        reminder_service,
        "dispatch_due_reminders",
        dispatch,
        raising=False,
    )

    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer test-cron-secret"},
    )

    assert response.status_code == 401
    dispatch.assert_not_called()


def test_dispatch_with_valid_token_returns_200(app, client, monkeypatch):
    app.config["CRON_SECRET"] = "test-cron-secret"
    summary = {"claimed": 12, "sent": 11, "failed": 1}
    dispatch = MagicMock(return_value=summary)
    monkeypatch.setattr(
        reminder_service,
        "dispatch_due_reminders",
        dispatch,
        raising=False,
    )

    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer test-cron-secret"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"data": summary}
    dispatch.assert_called_once_with()
