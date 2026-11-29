"""Logika frontend halaman Pengingat (PyScript)"""

import asyncio
import html
import json
from datetime import date, timedelta
from typing import Any

from pyodide.ffi import create_proxy, to_js
from pyscript import document, window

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

state: dict[str, Any] = {
    "notif_on": False,
    "busy": False,
    "subscription": None,
    "today_agendas": [],
    "tomorrow_agendas": [],
    "active_proxies": [],
}


def _track_proxy(proxy: Any) -> Any:
    state["active_proxies"].append(proxy)
    return proxy


def _release_proxy(proxy: Any) -> None:
    try:
        if proxy in state["active_proxies"]:
            state["active_proxies"].remove(proxy)
        proxy.destroy()
    except Exception:
        pass


def _esc(value: Any) -> str:
    return html.escape(str(value or ""))


def _extract_list_from_payload(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    for key in ("agendas", "items", "data", "results"):
        val = data.get(key)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
        if isinstance(val, dict):
            for nested_key in ("agendas", "items", "list"):
                nested = val.get(nested_key)
                if isinstance(nested, list):
                    return [x for x in nested if isinstance(x, dict)]
    return []


def _extract_error_message(payload: Any, fallback: str) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("detail") or fallback)
        if isinstance(err, str) and err.strip():
            return err
        for key in ("message", "detail"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val
    return fallback


def _extract_vapid_public_key(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    if isinstance(payload.get("public_key"), str):
        return payload["public_key"].strip()
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("public_key"), str):
        return data["public_key"].strip()
    return ""


def show_toast(message: str, is_error: bool = False) -> None:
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
    opts: dict[str, Any] = {
        "method": method,
        "headers": {"Content-Type": "application/json"},
    }
    if payload is not None:
        opts["body"] = json.dumps(payload)

    response = await window.fetch(url, to_js(opts))
    text = await response.text()
    try:
        parsed = json.loads(text) if text else {}
    except (json.JSONDecodeError, TypeError, ValueError):
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    return int(response.status), parsed


def _extract_time(item: dict[str, Any]) -> str:
    raw = str(
        item.get("start_dttm")
        or item.get("start_at")
        or item.get("deadline_dttm")
        or item.get("deadline")
        or ""
    )
    if "T" in raw:
        time_part = raw.split("T", 1)[1][:5]
        if ":" in time_part:
            return time_part.replace(":", ".")
    if " " in raw:
        parts = raw.split(" ", 1)
        if ":" in parts[1]:
            return parts[1][:5].replace(":", ".")
    return str(item.get("time") or "00.00").replace(":", ".")


def _half_hour_before(hhmm: str) -> str:
    parts = str(hhmm or "00.00").replace(".", ":").split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1][:2]) if len(parts) > 1 else 0
        total = (hour * 60 + minute - 30) % (24 * 60)
        return f"{total // 60:02d}.{total % 60:02d}"
    except (TypeError, ValueError, IndexError):
        return "00.00"


def _format_today(today: date) -> str:
    return f"{DAYS_ID[today.weekday()]}, {today.day} {MONTHS_ID[today.month - 1]} {today.year}"


def render_bell() -> None:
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
    today = date.today()
    combined = [("Hari ini", item) for item in state["today_agendas"]] + [
        ("Besok", item) for item in state["tomorrow_agendas"]
    ]

    task_items = [
        item
        for _, item in combined
        if str(item.get("agenda_typ") or item.get("type") or item.get("category") or "").upper()
        == "TUGAS"
    ]
    class_items = [
        (day_label, item)
        for day_label, item in combined
        if str(item.get("agenda_typ") or item.get("type") or item.get("category") or "").upper()
        == "KULIAH"
    ]

    summary = document.getElementById("summary")
    if summary:
        tomorrow_classes = [
            item for day_label, item in class_items if day_label == "Besok"
        ]
        if tomorrow_classes:
            names = [
                f"{_esc(item.get('title') or item.get('name') or 'Kuliah')} ({_extract_time(item)} WIB)"
                for item in tomorrow_classes
            ]
            summary.innerHTML = (
                "<b>Ringkasan kuliah besok dikirim pukul 19.00 WIB</b>"
                + ", ".join(names)
            )
        else:
            summary.innerHTML = (
                "<b>Ringkasan kuliah besok dikirim pukul 19.00 WIB</b>"
                "Tidak ada jadwal kuliah besok."
            )

    tasks = document.getElementById("tasks")
    if tasks:
        tasks.setAttribute("aria-busy", "false")
        if not task_items:
            tasks.innerHTML = (
                '<div class="empty">Tidak ada tugas pada hari ini atau besok.</div>'
            )
        else:
            rows = []
            for item in task_items:
                title = _esc(item.get("title") or item.get("name") or "Tugas")
                course = _esc(
                    item.get("course_name")
                    or item.get("course")
                    or item.get("subject")
                    or "Mata kuliah"
                )
                deadline = str(
                    item.get("deadline_dttm")
                    or item.get("deadline")
                    or item.get("due_date")
                    or item.get("date")
                    or ""
                )[:10]
                badge = "Tugas"
                try:
                    days = (date.fromisoformat(deadline) - today).days
                    badge = f"H-{max(0, days)}"
                except ValueError:
                    pass
                rows.append(
                    '<div class="rw"><div class="grow">'
                    f'<b>{title}</b><div class="t">{course} &middot; {_esc(deadline)}</div>'
                    "</div>"
                    f'<span class="badge warn">{_esc(badge)}</span></div>'
                )
            tasks.innerHTML = "".join(rows)

    classes = document.getElementById("classes")
    if classes:
        classes.setAttribute("aria-busy", "false")
        if not class_items:
            classes.innerHTML = (
                '<div class="empty">Tidak ada jadwal kuliah pada hari ini atau besok.</div>'
            )
        else:
            rows = []
            for day_label, item in class_items:
                title = _esc(item.get("title") or item.get("name") or "Kuliah")
                start = _extract_time(item)
                loc = _esc(
                    item.get("class_loc")
                    or item.get("room")
                    or item.get("location")
                    or "-"
                )
                reminder = _half_hour_before(start)
                rows.append(
                    '<div class="rw"><div class="grow">'
                    f'<b>{title}</b><div class="t">{day_label} &middot; {start} WIB &middot; {loc}</div>'
                    "</div>"
                    f'<span class="badge kul">Diingatkan {reminder}</span></div>'
                )
            classes.innerHTML = "".join(rows)


async def load_agendas() -> None:
    today = date.today()
    tomorrow = today + timedelta(days=1)
    for target, key in ((today, "today_agendas"), (tomorrow, "tomorrow_agendas")):
        try:
            status, data = await _fetch_json(
                f"/api/calendar/day?date={target.isoformat()}"
            )
            state[key] = _extract_list_from_payload(data) if status == 200 else []
        except Exception:
            state[key] = []
    render_agendas()


def _decode_vapid_key(public_key: str) -> Any:
    cleaned = "".join(str(public_key).split())
    padding = "=" * ((4 - len(cleaned) % 4) % 4)
    base64 = (cleaned + padding).replace("-", "+").replace("_", "/")
    decoded = window.atob(base64)
    arr = window.Uint8Array.new(len(decoded))
    for idx in range(len(decoded)):
        arr[idx] = ord(decoded[idx])
    return arr


async def _register_sw_with_fallback() -> Any:
    sw_container = getattr(window.navigator, "serviceWorker", None)
    if sw_container is None:
        raise RuntimeError("Browser tidak mendukung Service Worker.")

    last_err: Exception | None = None
    for sw_url in SW_CANDIDATES:
        try:
            scope = "/" if sw_url == "/sw.js" else None
            if scope:
                await sw_container.register(sw_url, to_js({"scope": scope}))
            else:
                await sw_container.register(sw_url)
            return await sw_container.ready
        except Exception as exc:
            last_err = exc
    raise last_err or RuntimeError("Gagal mendaftarkan Service Worker.")


async def _request_notification_permission() -> str:
    notif = getattr(window, "Notification", None)
    if notif is None:
        return "denied"
    current = str(getattr(notif, "permission", "default"))
    if current != "default":
        return current
    promise_or_val = notif.requestPermission()
    if hasattr(promise_or_val, "__await__"):
        result = await promise_or_val
        return str(result)
    return str(promise_or_val or "default")


def _subscription_payload(subscription: Any) -> dict[str, Any]:
    raw = subscription.toJSON()
    if hasattr(raw, "to_py"):
        data = raw.to_py()
    else:
        data = dict(raw) if raw else {}
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    return {
        "endpoint": str(data.get("endpoint") or ""),
        "p256dh": str(keys.get("p256dh") or ""),
        "auth": str(keys.get("auth") or ""),
        "keys": {
            "p256dh": str(keys.get("p256dh") or ""),
            "auth": str(keys.get("auth") or ""),
        },
    }


async def enable_notifications() -> None:
    permission = await _request_notification_permission()
    if permission != "granted":
        show_toast("Izin notifikasi diblokir. Aktifkan izin situs di browser.", True)
        return

    status, payload = await _fetch_json("/api/reminders/vapid-public-key")
    if status != 200:
        show_toast(_extract_error_message(payload, "VAPID belum tersedia"), True)
        return

    public_key = _extract_vapid_public_key(payload)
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
        "/api/reminders/subscribe",
        "POST",
        body,
    )
    if sub_status not in (200, 201):
        show_toast(
            _extract_error_message(response, "Gagal menyimpan subscription"),
            True,
        )
        return

    state["subscription"] = subscription
    state["notif_on"] = True
    try:
        window.localStorage.setItem(STORAGE_KEY, "true")
    except Exception:
        pass
    render_bell()
    render_agendas()
    show_toast("Notifikasi berhasil diaktifkan")


async def disable_notifications() -> None:
    endpoint = ""
    if state["subscription"] is not None:
        endpoint = str(getattr(state["subscription"], "endpoint", "") or "")
    else:
        try:
            sw_container = getattr(window.navigator, "serviceWorker", None)
            if sw_container is not None:
                registration = await sw_container.ready
                subscription = await registration.pushManager.getSubscription()
                if subscription:
                    endpoint = str(getattr(subscription, "endpoint", "") or "")
                    await subscription.unsubscribe()
        except Exception:
            endpoint = ""

    if endpoint:
        status, response = await _fetch_json(
            "/api/reminders/unsubscribe",
            "POST",
            {"endpoint": endpoint},
        )
        if status not in (200, 204, 404):
            show_toast(
                _extract_error_message(response, "Gagal menonaktifkan subscription"),
                True,
            )
            return

    state["subscription"] = None
    state["notif_on"] = False
    try:
        window.localStorage.setItem(STORAGE_KEY, "false")
    except Exception:
        pass
    render_bell()
    render_agendas()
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
    except Exception as exc:
        show_toast(f"Terjadi gangguan: {exc}", True)
    finally:
        state["busy"] = False
        render_bell()


async def init_page() -> None:
    today = document.getElementById("today")
    if today:
        today.textContent = _format_today(date.today()) + " · waktu WIB"
    try:
        state["notif_on"] = window.localStorage.getItem(STORAGE_KEY) == "true"
    except Exception:
        state["notif_on"] = False

    render_bell()

    button = document.getElementById("bell")
    if button:
        click_proxy = _track_proxy(
            create_proxy(lambda event: asyncio.ensure_future(on_toggle(event)))
        )
        button.addEventListener("click", click_proxy)

    await load_agendas()


asyncio.ensure_future(init_page())
