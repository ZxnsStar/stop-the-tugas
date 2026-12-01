from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import create_app


class MockServices(SimpleNamespace):
    pass


@pytest.fixture
def services():
    return MockServices()


@pytest.fixture
def app(services):
    flask_app = create_app(
        {
            "TESTING": True,
            "API_SERVICES": services,
            "VAPID_PUBLIC_KEY": "test-public-key",
            "CRON_SECRET": "test-secret",
        }
    )
    flask_app.extensions["mock_services"] = services
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()
