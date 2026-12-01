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
