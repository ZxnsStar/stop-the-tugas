from __future__ import annotations


def test_vapid_public_key(client, app):
    app.config["VAPID_PUBLIC_KEY"] = "test-public-key"

    response = client.get("/api/v1/reminders/vapid-public-key")

    assert response.status_code == 200
    assert response.get_json() == {"data": {"public_key": "test-public-key"}}


def test_vapid_public_key_unavailable(client, app, monkeypatch):
    app.config["VAPID_PUBLIC_KEY"] = ""
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)

    response = client.get("/api/v1/reminders/vapid-public-key")

    assert response.status_code == 503


def test_save_subscription_accepts_browser_shape(client, services):
    services.save_subscription = lambda payload: {
        "subscription_id": 1,
        "endpoint": payload["endpoint"],
        "created_at": "2026-11-29T14:00:00+07:00",
    }
    payload = {
        "endpoint": "https://push.example/subscription",
        "keys": {"p256dh": "CLIENT_PUBLIC_KEY", "auth": "CLIENT_AUTH_SECRET"},
    }

    response = client.put("/api/v1/reminders/subscriptions", json=payload)

    assert response.status_code == 201


def test_save_subscription_accepts_contract_shape(client, services):
    def save(payload):
        assert payload["p256dh"] == "CLIENT_PUBLIC_KEY"
        assert payload["auth"] == "CLIENT_AUTH_SECRET"
        return {
            "subscription_id": 1,
            "endpoint": payload["endpoint"],
            "created_at": "2026-11-29T14:00:00+07:00",
        }

    services.save_subscription = save
    response = client.put(
        "/api/v1/reminders/subscriptions",
        json={
            "endpoint": "https://push.example/subscription",
            "p256dh": "CLIENT_PUBLIC_KEY",
            "auth": "CLIENT_AUTH_SECRET",
        },
    )

    assert response.status_code == 201
    assert response.get_json()["data"]["subscription_id"] == 1


def test_delete_subscription(client, services):
    services.delete_subscription = lambda endpoint: True

    response = client.delete(
        "/api/v1/reminders/subscriptions",
        json={"endpoint": "https://push.example/subscription"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"data": {"deleted": True}}


def test_dispatch_requires_valid_cron_token(client, app):
    app.config["CRON_SECRET"] = "secret"

    response = client.post("/api/v1/reminders/dispatch")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"


def test_dispatch_success(client, app, services):
    app.config["CRON_SECRET"] = "secret"
    services.dispatch_reminders = lambda: {"claimed": 12, "sent": 11, "failed": 1}

    response = client.post(
        "/api/v1/reminders/dispatch",
        headers={"Authorization": "Bearer secret"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"] == {"claimed": 12, "sent": 11, "failed": 1}
