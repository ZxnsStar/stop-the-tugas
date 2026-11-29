"""Logika frontend halaman Pengingat (PyScript)."""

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

state: dict[str, Any] = {
    "notif_on": False,
    "busy": False,
    "subscription": None,
    "today_agendas": [],
    "tomorrow_agendas": [],
}


def _esc(value: Any) -> str:
    return html.escape(str(value or ""))


def show_toast(message: str, is_error: bool = False) -> None:
    container = document.getElementById("toasts")
    if not container:
        return
    toast = document.createElement("div")
    toast.className = "toast error" if is_error else "toast"
    toast.textContent = message
    container.appendChild(toast)

    def dismiss() -> None:
        if toast.parentNode:
            toast.parentNode.removeChild(toast)

    window.setTimeout(create_proxy(dismiss), 4500)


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
    return int(response.status), parsed


def _extract_time(item: dict[str, Any]) -> str:
    raw = str(item.get("start_dttm") or item.get("start_at") or "")
    if "T" in raw:
        return raw.split("T", 1)[1][:5].replace(":", ".")
    return str(item.get("time") or "00.00").replace(":", ".")


def _half_hour_before(hhmm: str) -> str:
    parts = hhmm.replace(".", ":").split(":")
    try:
        total = int(parts[0]) * 60 + int(parts[1] if len(parts) > 1 else "0")
        total = max(0, total - 30)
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
        if str(item.get("agenda_typ") or item.get("type") or "").upper() == "TUGAS"
    ]
    class_items = [
        (day_label, item)
        for day_label, item in combined
        if str(item.get("agenda_typ") or item.get("type") or "").upper() == "KULIAH"
    ]

    summary = document.getElementById("summary")
    if summary:
        tomorrow_classes = [
            item for day_label, item in class_items if day_label == "Besok"
        ]
        if tomorrow_classes:
            names = []
            for item in tomorrow_classes:
                name = _esc(item.get("title") or "Kuliah")
                start = _extract_time(item)
                names.append(f"{name} ({start} WIB)")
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
                title = _esc(item.get("title") or "Tugas")
                course = _esc(
                    item.get("course_name") or item.get("course") or "Mata kuliah"
                )
                deadline = str(item.get("deadline_dttm") or item.get("deadline") or "")[
                    :10
                ]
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
            classes.innerHTML = '<div class="empty">Tidak ada jadwal kuliah pada hari ini atau besok.</div>'
        else:
            rows = []
            for day_label, item in class_items:
                title = _esc(item.get("title") or "Kuliah")
                start = _extract_time(item)
                loc = _esc(item.get("class_loc") or item.get("room") or "-")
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
            items = (
                data.get("agendas") if status == 200 and isinstance(data, dict) else []
            )
            state[key] = items if isinstance(items, list) else []
        except Exception:  # noqa: BLE001
            state[key] = []
    render_agendas()


def _subscription_payload(subscription: Any) -> dict[str, str]:
    data = subscription.toJSON()
    keys = data.get("keys")
    return {
        "endpoint": str(data.get("endpoint")),
        "p256dh": str(keys.get("p256dh")),
        "auth": str(keys.get("auth")),
    }


async def enable_notifications() -> None:
    permission = await window.Notification.requestPermission()
    if str(permission) != "granted":
        show_toast("Izin notifikasi diblokir. Aktifkan izin situs di browser.", True)
        return

    status, payload = await _fetch_json("/api/v1/reminders/vapid-public-key")
    if status != 200:
        error = payload.get("error", {})
        show_toast(str(error.get("message", "VAPID belum tersedia")), True)
        return

    public_key = payload.get("data", {}).get("public_key")
    if not public_key:
        show_toast("VAPID public key tidak tersedia.", True)
        return

    await window.navigator.serviceWorker.register("/static/js/sw.js")
    registration = await window.navigator.serviceWorker.ready

    padding = "=" * ((4 - len(public_key) % 4) % 4)
    base64 = (public_key + padding).replace("-", "+").replace("_", "/")
    decoded = window.atob(base64)
    key = window.Uint8Array.new(len(decoded))
    for index in range(len(decoded)):
        key[index] = ord(decoded[index])

    subscription = await registration.pushManager.subscribe(
        to_js(
            {
                "userVisibleOnly": True,
                "applicationServerKey": key,
            }
        )
    )
    body = _subscription_payload(subscription)
    status, response = await _fetch_json(
        "/api/v1/reminders/subscriptions",
        "PUT",
        body,
    )
    if status != 201:
        error = response.get("error", {})
        show_toast(str(error.get("message", "Gagal menyimpan subscription")), True)
        return

    state["subscription"] = subscription
    state["notif_on"] = True
    window.localStorage.setItem(STORAGE_KEY, "true")
    render_bell()
    render_agendas()
    show_toast("Notifikasi berhasil diaktifkan")


async def disable_notifications() -> None:
    endpoint = None
    if state["subscription"] is not None:
        endpoint = str(state["subscription"].endpoint)
    else:
        try:
            registration = await window.navigator.serviceWorker.ready
            subscription = await registration.pushManager.getSubscription()
            if subscription:
                endpoint = str(subscription.endpoint)
                await subscription.unsubscribe()
        except Exception:  # noqa: BLE001
            endpoint = None

    if endpoint:
        status, response = await _fetch_json(
            "/api/v1/reminders/subscriptions",
            "DELETE",
            {"endpoint": endpoint},
        )
        if status not in (200, 404):
            error = response.get("error", {})
            show_toast(
                str(error.get("message", "Gagal menonaktifkan subscription")), True
            )
            return
    state["subscription"] = None
    state["notif_on"] = False
    window.localStorage.setItem(STORAGE_KEY, "false")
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
    except Exception as exc:  # noqa: BLE001
        show_toast(f"Terjadi gangguan: {exc}", True)
    finally:
        state["busy"] = False
        render_bell()


async def init_page() -> None:
    today = document.getElementById("today")
    if today:
        today.textContent = _format_today(date.today()) + " · waktu WIB"
    state["notif_on"] = window.localStorage.getItem(STORAGE_KEY) == "true"
    render_bell()
    button = document.getElementById("bell")
    if button:
        button.addEventListener(
            "click",
            create_proxy(lambda event: asyncio.ensure_future(on_toggle(event))),
        )
    await load_agendas()


asyncio.ensure_future(init_page())
