"""Contract tests for reminder and Web Push endpoints."""


def test_get_vapid_public_key(client, monkeypatch):
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "test-public-key")

    response = client.get("/api/v1/reminders/vapid-public-key")

    assert response.status_code == 200
    assert response.get_json() == {"data": {"public_key": "test-public-key"}}


def test_get_vapid_public_key_without_configuration_returns_503(
    client, monkeypatch
):
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)

    response = client.get("/api/v1/reminders/vapid-public-key")

    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "service_unavailable"


def test_save_subscription_without_required_fields_returns_400(client):
    response = client.put(
        "/api/v1/reminders/subscriptions",
        json={"endpoint": "https://push.example/subscription"},
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_delete_subscription(client, services):
    deleted_endpoints = []
    services.delete_subscription = deleted_endpoints.append

    response = client.delete(
        "/api/v1/reminders/subscriptions",
        json={"endpoint": "https://push.example/subscription"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"data": {"deleted": True}}
    assert deleted_endpoints == ["https://push.example/subscription"]


def test_delete_subscription_missing_endpoint_returns_400(client, services):
    deleted_endpoints = []
    services.delete_subscription = deleted_endpoints.append

    response = client.delete("/api/v1/reminders/subscriptions", json={})

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"
    assert deleted_endpoints == []


def test_dispatch_without_authorization_returns_401(client, services, monkeypatch):
    monkeypatch.delenv("CRON_SECRET", raising=False)
    dispatch_calls = []
    services.dispatch_reminders = lambda: dispatch_calls.append(True)

    response = client.post("/api/v1/reminders/dispatch")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"
    assert dispatch_calls == []


def test_dispatch_with_invalid_token_returns_401(client, services, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    dispatch_calls = []
    services.dispatch_reminders = lambda: dispatch_calls.append(True)

    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"
    assert dispatch_calls == []


def test_dispatch_with_valid_token_returns_summary(client, services, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    summary = {"claimed": 12, "sent": 11, "failed": 1}
    dispatch_calls = []

    def dispatch():
        dispatch_calls.append(True)
        return summary

    services.dispatch_reminders = dispatch
    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer test-cron-secret"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"data": summary}
    assert dispatch_calls == [True]
