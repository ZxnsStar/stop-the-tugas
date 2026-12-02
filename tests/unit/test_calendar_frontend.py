import ast
import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


class FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self.ok = 200 <= status < 300
        self.payload = payload

    async def json(self):
        return self.payload


@pytest.fixture
def calendar_frontend(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    source = root / "app" / "static" / "py" / "kalender.py"

    pyodide = ModuleType("pyodide")
    pyodide.__path__ = []
    ffi = ModuleType("pyodide.ffi")
    ffi.create_proxy = lambda callback: callback

    class JsException(Exception):
        pass

    ffi.JsException = JsException
    http = ModuleType("pyodide.http")

    async def unused_fetch(*args, **kwargs):
        raise AssertionError("pyfetch should be replaced by the test")

    http.pyfetch = unused_fetch
    pyodide.ffi = ffi
    pyodide.http = http

    document = SimpleNamespace(addEventListener=lambda *args: None)
    window = SimpleNamespace(
        localStorage=SimpleNamespace(getItem=lambda key: ""),
        navigator=SimpleNamespace(),
    )
    pyscript = ModuleType("pyscript")
    pyscript.document = document
    pyscript.window = window

    monkeypatch.setitem(sys.modules, "pyodide", pyodide)
    monkeypatch.setitem(sys.modules, "pyodide.ffi", ffi)
    monkeypatch.setitem(sys.modules, "pyodide.http", http)
    monkeypatch.setitem(sys.modules, "pyscript", pyscript)

    spec = importlib.util.spec_from_file_location(
        "calendar_frontend_under_test", source
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)

    def discard_startup_task(coro):
        coro.close()

    with monkeypatch.context() as patch:
        patch.setattr(asyncio, "ensure_future", discard_startup_task)
        spec.loader.exec_module(module)

    return module


def test_api_courses_uses_live_endpoint_and_data_envelope(calendar_frontend):
    calls = []
    courses = [
        {"course_id": 5, "course_code": "SVRI261105", "course_name": "Basis Data"}
    ]

    async def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(200, {"data": courses})

    calendar_frontend.pyfetch = fetch

    result = asyncio.run(calendar_frontend.api_courses())

    assert result == courses
    assert calls == [("/api/v1/courses", {"headers": {"Accept": "application/json"}})]


def test_course_options_use_api_fields_and_remain_optional(calendar_frontend):
    calendar_frontend.S["courses"] = [
        {"course_id": 5, "course_code": "SVRI261105", "course_name": "Basis Data"}
    ]

    markup = calendar_frontend.field_course()

    assert "(Tanpa mata kuliah)" in markup
    assert 'value="5"' in markup
    assert "SVRI261105" in markup
    assert "Basis Data" in markup


def test_calendar_script_parses_with_python_311_grammar(calendar_frontend):
    source = Path(calendar_frontend.__file__).read_text(encoding="utf-8")

    ast.parse(source, feature_version=(3, 11))


def test_agenda_row_renders_details_with_middle_dot(calendar_frontend):
    markup = calendar_frontend.agenda_row(
        {
            "agenda_id": 11,
            "agenda_typ": "TUGAS",
            "title": "Laporan",
            "deadline_dttm": "2026-12-15T23:59:00+07:00",
            "course_code": "SVRI261105",
            "course_name": "Basis Data",
            "creator": "Ari",
        }
    )

    assert "SVRI261105 \u2013 Basis Data \u00b7 oleh Ari" in markup


@pytest.mark.parametrize(
    ("api_call", "url", "payload"),
    [
        (
            lambda frontend: frontend.api_bulan(2026, 12),
            "/api/v1/calendar/month?year=2026&month=12",
            {"data": ["2026-12-10"], "timezone": "Asia/Jakarta"},
        ),
        (
            lambda frontend: frontend.api_hari("2026-12-10"),
            "/api/v1/calendar/day?date=2026-12-10",
            {"data": [{"agenda_id": 3, "agenda_typ": "KULIAH"}]},
        ),
    ],
)
def test_calendar_get_calls_use_live_endpoints(
    calendar_frontend, api_call, url, payload
):
    calls = []

    async def fetch(request_url, **kwargs):
        calls.append((request_url, kwargs))
        return FakeResponse(200, payload)

    calendar_frontend.pyfetch = fetch

    result = asyncio.run(api_call(calendar_frontend))

    assert result == payload["data"]
    assert calls == [(url, {"headers": {"Accept": "application/json"}})]


def test_api_create_posts_documented_payload_and_unwraps_response(calendar_frontend):
    payload = {
        "agenda_typ": "TUGAS",
        "title": "Laporan praktikum",
        "deadline_dttm": "2026-12-15T23:59:00+07:00",
        "course_id": 5,
        "creator": "Ari",
    }
    created = {"agenda_id": 11, **payload}
    calls = []

    async def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(201, {"data": created})

    calendar_frontend.pyfetch = fetch

    result = asyncio.run(calendar_frontend.api_buat(payload))

    assert result == created
    url, options = calls[0]
    assert url == "/api/v1/agendas"
    assert options["method"] == "POST"
    assert options["headers"] == {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    assert json.loads(options["body"]) == payload


def test_api_delete_uses_documented_endpoint_and_confirms_envelope(calendar_frontend):
    calls = []

    async def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(200, {"data": {"deleted": True}})

    calendar_frontend.pyfetch = fetch

    asyncio.run(calendar_frontend.api_hapus(11))

    assert calls == [
        (
            "/api/v1/agendas/11",
            {"method": "DELETE", "headers": {"Accept": "application/json"}},
        )
    ]


def test_api_helpers_raise_on_failed_or_invalid_responses(calendar_frontend):
    async def failed_fetch(url, **kwargs):
        return FakeResponse(503, {"error": {"code": "service_unavailable"}})

    calendar_frontend.pyfetch = failed_fetch

    with pytest.raises(RuntimeError, match="courses request failed"):
        asyncio.run(calendar_frontend.api_courses())

    async def invalid_fetch(url, **kwargs):
        return FakeResponse(200, {"data": None})

    calendar_frontend.pyfetch = invalid_fetch

    with pytest.raises(TypeError, match="invalid data field"):
        asyncio.run(calendar_frontend.api_courses())


def test_creator_storage_failures_are_reported(calendar_frontend, monkeypatch):
    browser_exception = calendar_frontend._browser_exception_types()[0]

    def fail_read(_key):
        raise browser_exception("storage denied")

    def fail_write(_key, _value):
        raise browser_exception("storage denied")

    monkeypatch.setattr(calendar_frontend.window.localStorage, "getItem", fail_read)
    with pytest.warns(RuntimeWarning, match="Could not read creator"):
        assert calendar_frontend.baca_creator() == ""

    monkeypatch.setattr(
        calendar_frontend.window.localStorage, "setItem", fail_write, raising=False
    )
    with pytest.warns(RuntimeWarning, match="Could not save creator"):
        calendar_frontend.simpan_creator("Creator")
