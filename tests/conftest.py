from __future__ import annotations

from types import SimpleNamespace

import pytest
from flask import Flask

from api.calendar import create_blueprint as create_calendar_blueprint
from api.materials import create_blueprint as create_materials_blueprint
from api.reminders import create_blueprint as create_reminders_blueprint


class MockServices(SimpleNamespace):
    pass


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.config.update(TESTING=True)
    services = MockServices()
    flask_app.register_blueprint(create_calendar_blueprint(services))
    flask_app.register_blueprint(create_reminders_blueprint(services))
    flask_app.register_blueprint(create_materials_blueprint(services))
    flask_app.extensions["mock_services"] = services
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def services(app):
    return app.extensions["mock_services"]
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
