"""Logika frontend halaman Pengingat (PyScript)."""

import asyncio
import html
import json
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

DAYS_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
MONTHS_ID = [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]
STORAGE_KEY = "stop_the_tugas_notif_active_v1"
SW_CANDIDATES = ("/sw.js", "/static/js/sw.js")
API_BASE = "/api/v1"
WIB = ZoneInfo("Asia/Jakarta")

state: dict[str, Any] = {
    "notif_on": False,
    "busy": False,
    "subscription": None,
    "today_agendas": [],
    "tomorrow_agendas": [],
    "active_proxies": [],
}


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def esc(value: Any) -> str:
    return html.escape(str(value or ""))


def build_calendar_day_url(target_date: date, base_url: str = API_BASE) -> str:
    return f"{base_url.rstrip('/')}/calendar/day?date={target_date.isoformat()}"


def build_vapid_key_url(base_url: str = API_BASE) -> str:
    return f"{base_url.rstrip('/')}/reminders/vapid-public-key"


def build_subscriptions_url(base_url: str = API_BASE) -> str:
    return f"{base_url.rstrip('/')}/reminders/subscriptions"


def today_wib(now: datetime | None = None) -> date:
    if now is None:
        return datetime.now(WIB).date()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Datetime harus memiliki timezone.")
    return now.astimezone(WIB).date()


def _parse_datetime_wib(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(WIB)


def extract_date_wib(item: dict[str, Any]) -> date | None:
    raw = str(item.get("deadline_dttm") or item.get("deadline") or "").strip()
    parsed = _parse_datetime_wib(raw)
    if parsed is not None:
        return parsed.date()
    if len(raw) == 10:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return None


def build_subscription_body(raw_sub: dict[str, Any]) -> dict[str, str]:
    keys = raw_sub.get("keys") if isinstance(raw_sub.get("keys"), dict) else {}
    body = {
        "endpoint": str(raw_sub.get("endpoint") or "").strip(),
        "p256dh": str(raw_sub.get("p256dh") or keys.get("p256dh") or "").strip(),
        "auth": str(raw_sub.get("auth") or keys.get("auth") or "").strip(),
    }
    if not all(body.values()):
        raise ValueError("Subscription harus memiliki endpoint, p256dh, dan auth.")
    return body


def extract_list_from_payload(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []

    data = payload.get("data")
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def extract_error_message(payload: Any, fallback: str) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("detail") or err.get("code")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
        elif isinstance(err, str) and err.strip():
            return err.strip()

        for key in ("message", "detail"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return fallback


def extract_vapid_public_key(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("public_key"), str):
        key = data["public_key"].strip()
        if key:
            return key
    if isinstance(payload.get("public_key"), str):
        return payload["public_key"].strip()
    return ""


def parse_json_safely(raw_text: str) -> dict[str, Any]:
    if not raw_text:
        return {}
    try:
        parsed = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _normalize_hhmm(candidate: str) -> str | None:
    cleaned = candidate.strip().replace(".", ":")
    parts = cleaned.split(":")
    if len(parts) != 2 or not all(part.isdecimal() for part in parts):
        return None
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}.{minute:02d}"


def extract_time_wib(item: dict[str, Any]) -> str:
    for key in ("start_dttm", "deadline_dttm", "start_at", "deadline"):
        parsed = _parse_datetime_wib(item.get(key))
        if parsed is not None:
            return parsed.strftime("%H.%M")

    fallback_time = str(item.get("time") or "").strip()
    if fallback_time:
        normalized = _normalize_hhmm(fallback_time[:5])
        if normalized is not None:
            return normalized
    return "--.--"


def half_hour_before(hhmm: str) -> str:
    normalized = _normalize_hhmm(str(hhmm or ""))
    if normalized is None:
        return "--.--"
    hour_str, minute_str = normalized.split(".")
    total = (int(hour_str) * 60 + int(minute_str) - 30) % (24 * 60)
    return f"{total // 60:02d}.{total % 60:02d}"


def format_today_id(today: date) -> str:
    return f"{DAYS_ID[today.weekday()]}, {today.day} {MONTHS_ID[today.month - 1]} {today.year}"


def partition_agendas(
    today_agendas: list[dict[str, Any]],
    tomorrow_agendas: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
    combined = [("Hari ini", item) for item in today_agendas] + [
        ("Besok", item) for item in tomorrow_agendas
    ]
    tasks = [
        item
        for _, item in combined
        if str(item.get("agenda_typ") or item.get("type") or "").strip().upper()
        == "TUGAS"
    ]
    classes = [
        (day_label, item)
        for day_label, item in combined
        if str(item.get("agenda_typ") or item.get("type") or "").strip().upper()
        == "KULIAH"
    ]
    return tasks, classes


def build_summary_html(tomorrow_classes: list[dict[str, Any]]) -> str:
    header = "<b>Ringkasan kuliah besok dikirim pukul 19.00 WIB</b>"
    if not tomorrow_classes:
        return f"{header}Tidak ada jadwal kuliah besok."
    names = []
    for item in tomorrow_classes:
        time = extract_time_wib(item)
        time_label = f"{time} WIB" if time != "--.--" else "waktu tidak tersedia"
        names.append(f"{esc(item.get('title') or 'Kuliah')} ({time_label})")
    return f"{header}" + ", ".join(names)


def build_tasks_html(task_items: list[dict[str, Any]], today: date) -> str:
    if not task_items:
        return '<div class="empty">Tidak ada tugas pada hari ini atau besok.</div>'

    rows: list[str] = []
    for item in task_items:
        title = esc(item.get("title") or "Tugas")
        course = esc(
            item.get("course_name") or item.get("course_code") or "Mata kuliah"
        )
        deadline_date = extract_date_wib(item)
        badge = "Tugas"
        meta_date = ""
        if deadline_date is not None:
            days = (deadline_date - today).days
            badge = f"H-{max(0, days)}"
            meta_date = f" &middot; {esc(deadline_date.isoformat())}"
        rows.append(
            '<div class="rw"><div class="grow">'
            f'<b>{title}</b><div class="t">{course}{meta_date}</div>'
            "</div>"
            f'<span class="badge warn">{esc(badge)}</span></div>'
        )
    return "".join(rows)


def build_classes_html(class_items: list[tuple[str, dict[str, Any]]]) -> str:
    if not class_items:
        return (
            '<div class="empty">Tidak ada jadwal kuliah pada hari ini atau besok.</div>'
        )

    rows: list[str] = []
    for day_label, item in class_items:
        title = esc(item.get("title") or "Kuliah")
        start = extract_time_wib(item)
        start_label = f"{start} WIB" if start != "--.--" else "Waktu tidak tersedia"
        loc = esc(item.get("class_loc") or item.get("room") or "-")
        reminder = half_hour_before(start)
        reminder_label = (
            f"Diingatkan {reminder}" if reminder != "--.--" else "Waktu tidak tersedia"
        )
        rows.append(
            '<div class="rw"><div class="grow">'
            f'<b>{title}</b><div class="t">{esc(day_label)} &middot; {start_label} &middot; {loc}</div>'
            "</div>"
            f'<span class="badge kul">{reminder_label}</span></div>'
        )
    return "".join(rows)


# ---------------------------------------------------------------------------
# PyScript / Browser runtime adapters
# ---------------------------------------------------------------------------


def _runtime_modules() -> tuple[Any, Any, Any, Any]:
    from pyodide.ffi import create_proxy, to_js
    from pyscript import document, window

    return create_proxy, to_js, document, window


def _browser_exception_types() -> tuple[type[BaseException], ...]:
    try:
        from pyodide.ffi import JsException
    except ModuleNotFoundError:
        return (RuntimeError,)
    return (JsException,)


def _set_notif_storage(enabled: bool) -> None:
    _, _, _, window = _runtime_modules()
    window.localStorage.setItem(STORAGE_KEY, "true" if enabled else "false")


def _track_proxy(proxy: Any) -> Any:
    state["active_proxies"].append(proxy)
    return proxy


def _release_proxy(proxy: Any) -> None:
    if proxy not in state["active_proxies"]:
        return
    state["active_proxies"].remove(proxy)
    proxy.destroy()


def show_toast(message: str, is_error: bool = False) -> None:
    create_proxy, _, document, window = _runtime_modules()
    container = document.getElementById("toasts")
    if not container:
        return

    toast = document.createElement("div")
    toast.className = "toast error" if is_error else "toast"
    toast.textContent = message
    container.appendChild(toast)

    timeout_holder: list[Any] = [None]

    def dismiss() -> None:
        if timeout_holder[0] is not None:
            _release_proxy(timeout_holder[0])
            timeout_holder[0] = None
        if toast.parentNode:
            toast.parentNode.removeChild(toast)

    cb_proxy = _track_proxy(create_proxy(dismiss))
    timeout_holder[0] = cb_proxy
    window.setTimeout(cb_proxy, 4500)


async def _fetch_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    _, to_js, _, window = _runtime_modules()
    opts: dict[str, Any] = {
        "method": method,
        "headers": {"Content-Type": "application/json"},
    }
    if payload is not None:
        opts["body"] = json.dumps(payload)

    response = await window.fetch(url, to_js(opts))
    text = await response.text()
    return int(response.status), parse_json_safely(text)


def render_bell() -> None:
    _, _, document, _ = _runtime_modules()
    button = document.getElementById("bell")
    label = document.getElementById("bell-label")
    help_text = document.getElementById("bell-help")
    active = bool(state["notif_on"])

    if button:
        button.disabled = bool(state["busy"])
        button.setAttribute("aria-pressed", "true" if active else "false")
        button.classList.toggle("pr", active)

    if label:
        label.textContent = "Notifikasi aktif" if active else "Aktifkan notifikasi"

    if help_text:
        help_text.textContent = (
            "Pengingat H-7, H-3, H-1 untuk tugas dan jadwal kuliah sesuai WIB."
            if active
            else "Klik lonceng untuk menerima notifikasi pengingat."
        )


def render_agendas() -> None:
    _, _, document, _ = _runtime_modules()
    today = today_wib()
    task_items, class_items = partition_agendas(
        state["today_agendas"],
        state["tomorrow_agendas"],
    )

    summary = document.getElementById("summary")
    if summary:
        tomorrow_classes = [
            item for day_label, item in class_items if day_label == "Besok"
        ]
        summary.innerHTML = build_summary_html(tomorrow_classes)

    tasks = document.getElementById("tasks")
    if tasks:
        tasks.setAttribute("aria-busy", "false")
        tasks.innerHTML = build_tasks_html(task_items, today)

    classes = document.getElementById("classes")
    if classes:
        classes.setAttribute("aria-busy", "false")
        classes.innerHTML = build_classes_html(class_items)


async def load_agendas() -> None:
    today = today_wib()
    tomorrow = today + timedelta(days=1)
    errors = []
    for target, key in ((today, "today_agendas"), (tomorrow, "tomorrow_agendas")):
        try:
            status, data = await _fetch_json(build_calendar_day_url(target))
        except _browser_exception_types() as exc:
            errors.append(f"{target.isoformat()}: {exc}")
            continue

        if status != 200:
            errors.append(
                f"{target.isoformat()}: "
                f"{extract_error_message(data, 'Gagal memuat agenda.')}"
            )
            continue
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("data"), list)
            or data.get("timezone") != "Asia/Jakarta"
            or any(not isinstance(item, dict) for item in data["data"])
        ):
            errors.append(f"{target.isoformat()}: Format response agenda tidak valid.")
            continue
        state[key] = data["data"]

    if errors:
        show_toast("Gagal memuat agenda. " + " ".join(errors), True)
    render_agendas()


def _decode_vapid_key(public_key: str) -> Any:
    _, _, _, window = _runtime_modules()
    cleaned = "".join(str(public_key).split())
    padding = "=" * ((4 - len(cleaned) % 4) % 4)
    base64 = (cleaned + padding).replace("-", "+").replace("_", "/")
    decoded = window.atob(base64)
    arr = window.Uint8Array.new(len(decoded))
    for idx in range(len(decoded)):
        arr[idx] = ord(decoded[idx])
    return arr


async def _register_sw_with_fallback() -> Any:
    _, to_js, _, window = _runtime_modules()
    sw_container = getattr(window.navigator, "serviceWorker", None)
    if sw_container is None:
        raise RuntimeError("Browser tidak mendukung Service Worker.")

    last_err: Exception | None = None
    for sw_url in SW_CANDIDATES:
        try:
            if sw_url == "/sw.js":
                await sw_container.register(sw_url, to_js({"scope": "/"}))
            else:
                await sw_container.register(sw_url)
            return await sw_container.ready
        except _browser_exception_types() as exc:
            last_err = exc
    raise last_err or RuntimeError("Gagal mendaftarkan Service Worker.")


async def _request_notification_permission() -> str:
    _, _, _, window = _runtime_modules()
    notif = getattr(window, "Notification", None)
    if notif is None:
        return "denied"
    current = str(getattr(notif, "permission", "default"))
    if current != "default":
        return current
    promise_or_val = notif.requestPermission()
    if hasattr(promise_or_val, "__await__"):
        return str(await promise_or_val)
    return str(promise_or_val or "default")


def _subscription_payload(subscription: Any) -> dict[str, str]:
    raw = subscription.toJSON()
    data = raw.to_py() if hasattr(raw, "to_py") else (dict(raw) if raw else {})
    return build_subscription_body(data if isinstance(data, dict) else {})


async def enable_notifications() -> None:
    _, to_js, _, _ = _runtime_modules()
    permission = await _request_notification_permission()
    if permission != "granted":
        show_toast("Izin notifikasi diblokir. Aktifkan izin situs di browser.", True)
        return

    status, payload = await _fetch_json(build_vapid_key_url())
    if status != 200:
        show_toast(extract_error_message(payload, "VAPID belum tersedia"), True)
        return

    public_key = extract_vapid_public_key(payload)
    if not public_key:
        show_toast("VAPID public key tidak tersedia.", True)
        return

    registration = await _register_sw_with_fallback()
    key = _decode_vapid_key(public_key)

    subscription = await registration.pushManager.subscribe(
        to_js(
            {
                "userVisibleOnly": True,
                "applicationServerKey": key,
            }
        )
    )
    body = _subscription_payload(subscription)
    sub_status, response = await _fetch_json(
        build_subscriptions_url(),
        "PUT",
        body,
    )
    if sub_status not in (200, 201) or not isinstance(response.get("data"), dict):
        show_toast(
            extract_error_message(response, "Gagal menyimpan subscription"),
            True,
        )
        return

    state["subscription"] = subscription
    state["notif_on"] = True
    _set_notif_storage(True)
    render_bell()
    render_agendas()
    show_toast("Notifikasi berhasil diaktifkan")


async def disable_notifications() -> None:
    subscription = state["subscription"]
    if subscription is None:
        try:
            _, _, _, window = _runtime_modules()
            sw_container = getattr(window.navigator, "serviceWorker", None)
            if sw_container is None:
                raise RuntimeError("Service Worker tidak tersedia.")
            registration = await sw_container.ready
            subscription = await registration.pushManager.getSubscription()
        except _browser_exception_types() + (RuntimeError,) as exc:
            show_toast(f"Gagal memeriksa subscription browser: {exc}", True)
            return

    endpoint = str(getattr(subscription, "endpoint", "") or "")
    if not endpoint:
        show_toast("Endpoint subscription tidak tersedia.", True)
        return

    status, response = await _fetch_json(
        build_subscriptions_url(),
        "DELETE",
        {"endpoint": endpoint},
    )
    if (
        status != 200
        or not isinstance(response.get("data"), dict)
        or response["data"].get("deleted") is not True
    ):
        show_toast(
            extract_error_message(response, "Gagal menonaktifkan subscription"),
            True,
        )
        return

    unsubscribe_error = None
    try:
        await subscription.unsubscribe()
    except _browser_exception_types() + (RuntimeError,) as exc:
        unsubscribe_error = exc

    state["subscription"] = None
    state["notif_on"] = False
    _set_notif_storage(False)
    render_bell()
    render_agendas()
    if unsubscribe_error is not None:
        show_toast(
            f"Subscription server dihapus, tetapi browser gagal menonaktifkannya: {unsubscribe_error}",
            True,
        )
    else:
        show_toast("Notifikasi dinonaktifkan")


async def on_toggle(_event: Any) -> None:
    if state["busy"]:
        return
    state["busy"] = True
    render_bell()
    try:
        if state["notif_on"]:
            await disable_notifications()
        else:
            await enable_notifications()
    except _browser_exception_types() + (RuntimeError, ValueError) as exc:
        show_toast(f"Terjadi gangguan: {exc}", True)
    finally:
        state["busy"] = False
        render_bell()


async def init_page() -> None:
    create_proxy, _, document, window = _runtime_modules()
    today_el = document.getElementById("today")
    if today_el:
        today_el.textContent = f"{format_today_id(today_wib())} · waktu WIB"
    try:
        state["notif_on"] = window.localStorage.getItem(STORAGE_KEY) == "true"
    except _browser_exception_types() as exc:
        state["notif_on"] = False
        show_toast(f"Preferensi notifikasi tidak dapat dibaca: {exc}", True)

    render_bell()

    button = document.getElementById("bell")
    if button:
        click_proxy = _track_proxy(
            create_proxy(lambda event: asyncio.ensure_future(on_toggle(event)))
        )
        button.addEventListener("click", click_proxy)

    await load_agendas()


if __name__ == "__main__":
    try:
        asyncio.ensure_future(init_page())
    except RuntimeError:
        pass
