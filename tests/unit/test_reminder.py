"""Unit test untuk logika frontend halaman Pengingat (`reminder.py`)."""

import importlib.util
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_reminder_module():
    """Muat modul reminder PyScript yang menjadi target tes."""
    path = PROJECT_ROOT / "app" / "static" / "py" / "reminder.py"
    spec = importlib.util.spec_from_file_location("reminder", path)
    if spec is None or spec.loader is None:
        raise ModuleNotFoundError(f"Tidak dapat memuat modul reminder dari {path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reminder = _load_reminder_module()


class TestReminderContractAndParsing(unittest.TestCase):
    def test_v1_endpoints(self) -> None:
        self.assertEqual(
            reminder.build_calendar_day_url(date(2026, 12, 10)),
            "/api/v1/calendar/day?date=2026-12-10",
        )
        self.assertEqual(
            reminder.build_vapid_key_url(),
            "/api/v1/reminders/vapid-public-key",
        )
        self.assertEqual(
            reminder.build_subscriptions_url(),
            "/api/v1/reminders/subscriptions",
        )

    def test_extract_list_from_data_envelope(self) -> None:
        payload = {
            "data": [
                {"agenda_id": 2, "agenda_typ": "KULIAH", "title": "Kuliah Basis Data"},
                "invalid-item",
            ],
            "timezone": "Asia/Jakarta",
        }
        items = reminder.extract_list_from_payload(payload)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["agenda_id"], 2)
        self.assertEqual(reminder.extract_list_from_payload(None), [])
        self.assertEqual(
            reminder.extract_list_from_payload({"agendas": [items[0]]}), []
        )

    def test_extract_error_message_from_error_envelope(self) -> None:
        payload = {
            "error": {
                "code": "service_unavailable",
                "message": "VAPID belum dikonfigurasi",
            }
        }
        self.assertEqual(
            reminder.extract_error_message(payload, "Fallback"),
            "VAPID belum dikonfigurasi",
        )
        self.assertEqual(reminder.extract_error_message({}, "Fallback"), "Fallback")

    def test_extract_vapid_public_key(self) -> None:
        payload = {"data": {"public_key": "  PUBLIC_VAPID_KEY_123  "}}
        self.assertEqual(
            reminder.extract_vapid_public_key(payload),
            "PUBLIC_VAPID_KEY_123",
        )
        self.assertEqual(reminder.extract_vapid_public_key({"data": {}}), "")

    def test_build_subscription_body_excludes_expiration_time(self) -> None:
        raw_sub = {
            "endpoint": " https://push.example/subscription ",
            "expirationTime": None,
            "keys": {
                "p256dh": "CLIENT_PUBLIC_KEY",
                "auth": "CLIENT_AUTH_SECRET",
            },
        }
        body = reminder.build_subscription_body(raw_sub)
        self.assertEqual(
            body,
            {
                "endpoint": "https://push.example/subscription",
                "p256dh": "CLIENT_PUBLIC_KEY",
                "auth": "CLIENT_AUTH_SECRET",
            },
        )
        self.assertNotIn("expirationTime", body)

    def test_build_subscription_body_requires_all_contract_fields(self) -> None:
        with self.assertRaisesRegex(ValueError, "endpoint, p256dh, dan auth"):
            reminder.build_subscription_body(
                {"endpoint": "https://push.example/subscription"}
            )

    def test_parse_json_safely(self) -> None:
        self.assertEqual(reminder.parse_json_safely('{"data": []}'), {"data": []})
        self.assertEqual(reminder.parse_json_safely("[1, 2, 3]"), {})
        self.assertEqual(reminder.parse_json_safely("bukan-json"), {})
        self.assertEqual(reminder.parse_json_safely(""), {})


class TestReminderFormattingAndHtml(unittest.TestCase):
    def test_extract_time_wib_and_half_hour_before(self) -> None:
        start = reminder.extract_time_wib({"start_dttm": "2026-12-10T07:15:00+07:00"})
        self.assertEqual(start, "07.15")
        self.assertEqual(reminder.half_hour_before(start), "06.45")

    def test_datetime_with_non_wib_offset_is_converted_to_wib(self) -> None:
        item = {"start_dttm": "2026-12-10T00:15:00+09:00"}

        self.assertEqual(reminder.extract_time_wib(item), "22.15")
        self.assertEqual(
            reminder.extract_time_wib({"start_dttm": "2026-12-10T00:15:00Z"}),
            "07.15",
        )
        self.assertEqual(
            reminder.extract_date_wib({"deadline_dttm": "2026-12-10T00:15:00+09:00"}),
            date(2026, 12, 9),
        )

    def test_today_wib_uses_wib_calendar_date(self) -> None:
        now = reminder.datetime.fromisoformat("2026-12-10T00:15:00+09:00")

        self.assertEqual(reminder.today_wib(now), date(2026, 12, 9))
        with self.assertRaisesRegex(ValueError, "timezone"):
            reminder.today_wib(reminder.datetime(2026, 12, 10))

    def test_invalid_time_falls_back_cleanly(self) -> None:
        self.assertEqual(
            reminder.extract_time_wib({"start_dttm": "2026-12-10T99:99:00+07:00"}),
            "--.--",
        )
        self.assertEqual(
            reminder.extract_time_wib({"start_dttm": "2026-12-10T07:15:00"}),
            "--.--",
        )
        self.assertEqual(reminder.half_hour_before("25.90"), "--.--")
        self.assertEqual(reminder.half_hour_before("00.15"), "23.45")

    def test_partition_and_render_agendas(self) -> None:
        today = date(2026, 12, 1)
        tasks, classes = reminder.partition_agendas(
            [
                {
                    "agenda_typ": "TUGAS",
                    "title": "Laporan Praktikum",
                    "course_name": "Basis Data",
                    "deadline_dttm": "2026-12-04T23:59:00+07:00",
                }
            ],
            [
                {
                    "agenda_typ": "KULIAH",
                    "title": "Kuliah Pemrograman Komputer",
                    "start_dttm": "2026-12-02T09:15:00+07:00",
                    "class_loc": "HU 209",
                }
            ],
        )

        tasks_html = reminder.build_tasks_html(tasks, today)
        self.assertIn("Laporan Praktikum", tasks_html)
        self.assertIn("Basis Data", tasks_html)
        self.assertIn("H-3", tasks_html)

        classes_html = reminder.build_classes_html(classes)
        self.assertIn("Kuliah Pemrograman Komputer", classes_html)
        self.assertIn("09.15 WIB", classes_html)
        self.assertIn("Diingatkan 08.45", classes_html)

        summary_html = reminder.build_summary_html([item for _, item in classes])
        self.assertIn("Kuliah Pemrograman Komputer (09.15 WIB)", summary_html)

    def test_html_escaping_prevents_xss(self) -> None:
        tasks_html = reminder.build_tasks_html(
            [
                {
                    "agenda_typ": "TUGAS",
                    "title": '<script>alert("xss")</script>',
                    "course_name": "<b>Basis Data</b>",
                    "deadline_dttm": "2026-12-01T23:59:00+07:00",
                }
            ],
            date(2026, 12, 1),
        )
        self.assertNotIn("<script>", tasks_html)
        self.assertIn("&lt;script&gt;", tasks_html)

    def test_release_proxy_destroys_tracked_proxy_once(self) -> None:
        class DummyProxy:
            destroy_count = 0

            def destroy(self) -> None:
                self.destroy_count += 1

        proxy = DummyProxy()
        reminder.state["active_proxies"].append(proxy)

        reminder._release_proxy(proxy)
        reminder._release_proxy(proxy)

        self.assertEqual(proxy.destroy_count, 1)
        self.assertNotIn(proxy, reminder.state["active_proxies"])


class TestReminderAsyncFlows(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._orig_state = {
            "notif_on": reminder.state["notif_on"],
            "busy": reminder.state["busy"],
            "subscription": reminder.state["subscription"],
            "today_agendas": list(reminder.state["today_agendas"]),
            "tomorrow_agendas": list(reminder.state["tomorrow_agendas"]),
            "active_proxies": list(reminder.state["active_proxies"]),
        }

    def tearDown(self) -> None:
        reminder.state.update(self._orig_state)

    async def test_load_agendas_fetches_today_and_tomorrow(self) -> None:
        today = date(2026, 12, 1)
        tomorrow = today + timedelta(days=1)

        async def fake_fetch(url: str, method: str = "GET", payload: object = None):
            if f"date={today.isoformat()}" in url:
                return 200, {
                    "data": [
                        {"agenda_id": 1, "agenda_typ": "TUGAS", "title": "Tugas 1"}
                    ],
                    "timezone": "Asia/Jakarta",
                }
            if f"date={tomorrow.isoformat()}" in url:
                return 200, {
                    "data": [
                        {
                            "agenda_id": 2,
                            "agenda_typ": "KULIAH",
                            "title": "Kuliah 1",
                        }
                    ],
                    "timezone": "Asia/Jakarta",
                }
            return 404, {}

        with (
            patch.object(reminder, "today_wib", return_value=today),
            patch.object(reminder, "_fetch_json", side_effect=fake_fetch),
            patch.object(reminder, "render_agendas") as mock_render,
        ):
            await reminder.load_agendas()

        self.assertEqual(len(reminder.state["today_agendas"]), 1)
        self.assertEqual(len(reminder.state["tomorrow_agendas"]), 1)
        mock_render.assert_called_once()

    async def test_load_agendas_reports_api_errors_without_clearing_cached_data(
        self,
    ) -> None:
        today = date(2026, 12, 1)
        reminder.state["today_agendas"] = [{"agenda_id": 9, "title": "Cached"}]

        async def fake_fetch(url: str, method: str = "GET", payload: object = None):
            if f"date={today.isoformat()}" in url:
                return 503, {"error": {"message": "Adapter tidak tersedia"}}
            return 200, {"data": [], "timezone": "Asia/Jakarta"}

        with (
            patch.object(reminder, "today_wib", return_value=today),
            patch.object(reminder, "_fetch_json", side_effect=fake_fetch),
            patch.object(reminder, "render_agendas"),
            patch.object(reminder, "show_toast") as mock_toast,
        ):
            await reminder.load_agendas()

        self.assertEqual(reminder.state["today_agendas"][0]["title"], "Cached")
        mock_toast.assert_called_once()
        self.assertIn("Adapter tidak tersedia", mock_toast.call_args.args[0])

    async def test_load_agendas_reports_browser_request_errors(self) -> None:
        today = date(2026, 12, 1)

        async def failed_fetch(_url: str):
            raise RuntimeError("Browser fetch failed")

        with (
            patch.object(reminder, "today_wib", return_value=today),
            patch.object(reminder, "_fetch_json", side_effect=failed_fetch),
            patch.object(
                reminder, "_browser_exception_types", return_value=(RuntimeError,)
            ),
            patch.object(reminder, "render_agendas"),
            patch.object(reminder, "show_toast") as mock_toast,
        ):
            await reminder.load_agendas()

        mock_toast.assert_called_once()
        self.assertIn("Browser fetch failed", mock_toast.call_args.args[0])

    async def test_enable_notifications_success_puts_subscription(self) -> None:
        class DummySub:
            endpoint = "https://push.example/endpoint-1"

            def toJSON(self) -> dict[str, object]:
                return {
                    "endpoint": self.endpoint,
                    "keys": {"p256dh": "PUB_KEY", "auth": "AUTH_KEY"},
                }

        class DummyPushManager:
            async def subscribe(self, _opts: object) -> DummySub:
                return DummySub()

        class DummyReg:
            pushManager = DummyPushManager()

        calls: list[tuple[str, str, object]] = []

        async def fake_fetch(url: str, method: str = "GET", payload: object = None):
            calls.append((url, method, payload))
            if url.endswith("/vapid-public-key"):
                return 200, {"data": {"public_key": "BEl62iUYgUivxIkv69yViEuiBIa"}}
            if url.endswith("/subscriptions") and method == "PUT":
                return 201, {"data": {"subscription_id": 10}}
            return 400, {}

        with (
            patch.object(
                reminder,
                "_runtime_modules",
                return_value=(None, lambda value: value, None, None),
            ),
            patch.object(
                reminder,
                "_request_notification_permission",
                new=AsyncMock(return_value="granted"),
            ),
            patch.object(reminder, "_fetch_json", side_effect=fake_fetch),
            patch.object(
                reminder,
                "_register_sw_with_fallback",
                new=AsyncMock(return_value=DummyReg()),
            ),
            patch.object(reminder, "_decode_vapid_key", return_value="DECODED_KEY"),
            patch.object(reminder, "_set_notif_storage") as mock_storage,
            patch.object(reminder, "render_bell"),
            patch.object(reminder, "render_agendas"),
            patch.object(reminder, "show_toast"),
        ):
            await reminder.enable_notifications()

        self.assertTrue(reminder.state["notif_on"])
        self.assertEqual(
            calls[-1],
            (
                "/api/v1/reminders/subscriptions",
                "PUT",
                {
                    "endpoint": "https://push.example/endpoint-1",
                    "p256dh": "PUB_KEY",
                    "auth": "AUTH_KEY",
                },
            ),
        )
        mock_storage.assert_called_once_with(True)

    async def test_disable_notifications_deletes_subscription(self) -> None:
        class DummySub:
            endpoint = "https://push.example/endpoint-1"
            unsubscribe = AsyncMock(return_value=True)

        reminder.state["subscription"] = DummySub()
        reminder.state["notif_on"] = True

        with (
            patch.object(
                reminder,
                "_fetch_json",
                new=AsyncMock(return_value=(200, {"data": {"deleted": True}})),
            ) as mock_fetch,
            patch.object(reminder, "_set_notif_storage") as mock_storage,
            patch.object(reminder, "render_bell"),
            patch.object(reminder, "render_agendas"),
            patch.object(reminder, "show_toast"),
        ):
            await reminder.disable_notifications()

        self.assertFalse(reminder.state["notif_on"])
        self.assertIsNone(reminder.state["subscription"])
        mock_fetch.assert_awaited_once_with(
            "/api/v1/reminders/subscriptions",
            "DELETE",
            {"endpoint": "https://push.example/endpoint-1"},
        )
        mock_storage.assert_called_once_with(False)
        DummySub.unsubscribe.assert_awaited_once()

    async def test_disable_notifications_keeps_state_when_api_delete_fails(
        self,
    ) -> None:
        class DummySub:
            endpoint = "https://push.example/endpoint-1"
            unsubscribe = AsyncMock(return_value=True)

        subscription = DummySub()
        reminder.state["subscription"] = subscription
        reminder.state["notif_on"] = True

        with (
            patch.object(
                reminder,
                "_fetch_json",
                new=AsyncMock(
                    return_value=(503, {"error": {"message": "Unavailable"}})
                ),
            ),
            patch.object(reminder, "_set_notif_storage") as mock_storage,
            patch.object(reminder, "render_bell"),
            patch.object(reminder, "render_agendas"),
            patch.object(reminder, "show_toast") as mock_toast,
        ):
            await reminder.disable_notifications()

        self.assertTrue(reminder.state["notif_on"])
        self.assertIs(reminder.state["subscription"], subscription)
        subscription.unsubscribe.assert_not_awaited()
        mock_storage.assert_not_called()
        mock_toast.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
