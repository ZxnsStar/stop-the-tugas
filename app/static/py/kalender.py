"""Tab Kalender - Stop The Tugas (Tim C: Calendar & Schedules)

Hanya FRONTEND. Logika tampilan memakai Python (PyScript) dan berbicara
dengan backend lewat API v1:

  GET    /api/v1/calendar/month?year=2026&month=12  -> {"data": ["2026-12-07", ...], "timezone": "Asia/Jakarta"}
  GET    /api/v1/calendar/day?date=2026-12-10       -> {"data": [Agenda...], "timezone": "Asia/Jakarta"}
  POST   /api/v1/agendas                            -> 201 {"data": Agenda}
  DELETE /api/v1/agendas/{agenda_id}                -> 200 {"data": {"deleted": true}}

Agenda: agenda_id, agenda_typ (TUGAS|KULIAH), title, description, start_dttm, end_dttm,
        deadline_dttm, class_loc, created_at, course_id, course_code, course_name, creator
  TUGAS  -> deadline_dttm terisi (start_dttm, end_dttm, class_loc = null)
  KULIAH -> start_dttm, (end_dttm opsional), class_loc
  Waktu berformat ISO-8601 dengan offset, contoh 2026-12-15T23:59:00+07:00
"""

import asyncio
import calendar
import json
import re
import warnings
from datetime import date, datetime, timedelta, timezone
from html import escape

from pyodide.ffi import create_proxy
from pyodide.http import pyfetch
from pyscript import document, window

# ============ 1. PENGATURAN (edit di sini) ============
CONFIG = {
    "API_BASE": "/api/v1",  # awalan endpoint backend
    "CREATOR_KEY": "stop-the-tugas-creator",  # nama pembuat agenda disimpan di localStorage
}

# ============ 2. HELPER ============
WIB = timezone(timedelta(hours=7))  # Asia/Jakarta (tanpa DST)
AKHIR = datetime(9999, 12, 31, tzinfo=WIB)
NAMA_BULAN = [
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
NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
HARI_SINGKAT = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]


def q(selector):
    return document.querySelector(selector)


def esc(teks):
    return escape(str(teks), quote=True)


def hari_ini():
    """'Hari ini' selalu menurut WIB, bukan zona waktu perangkat."""
    return datetime.now(WIB).date()


def key_of(d):
    return d.isoformat()  # date -> "2026-12-10"


def parse_key(k):
    return date.fromisoformat(k)


def label_panjang(d):
    return f"{NAMA_HARI[d.weekday()]}, {d.day} {NAMA_BULAN[d.month - 1]} {d.year}"


def fmt_jam(t):
    return t.replace(":", ".")  # "08:00" -> "08.00"


def cari_item(daftar, id_):
    for item in daftar:
        if str(item["agenda_id"]) == str(id_):
            return item
    return None


def validasi_jam(teks):
    """'08.00' atau '8:30' -> '08:00' / '08:30'. Format salah -> None."""
    cocok = re.fullmatch(r"(\d{1,2})[.:](\d{2})", str(teks).strip())
    if not cocok:
        return None
    jam, menit = int(cocok.group(1)), int(cocok.group(2))
    if jam > 23 or menit > 59:
        return None
    return f"{jam:02d}:{menit:02d}"


def buat_iso(tanggal_key, jam):
    """('2026-12-15', '23:59') -> '2026-12-15T23:59:00+07:00' (format yang diminta API)."""
    return f"{tanggal_key}T{jam}:00+07:00"


def baca_waktu(iso):
    """Teks ISO-8601 -> datetime WIB. Kosong / gagal -> None."""
    try:
        return datetime.fromisoformat(iso).astimezone(WIB)
    except (TypeError, ValueError):
        return None


def waktu_mulai(i):
    """Waktu utama agenda: deadline_dttm untuk TUGAS, start_dttm untuk KULIAH (bisa None)."""
    return baca_waktu(
        i.get("deadline_dttm")
        if i.get("agenda_typ") == "TUGAS"
        else i.get("start_dttm")
    )


def tanggal_item(i):
    w = waktu_mulai(i)
    return key_of(w.date()) if w else None


def _browser_exception_types() -> tuple[type[BaseException], ...]:
    try:
        from pyodide.ffi import JsException
    except ModuleNotFoundError:
        return (RuntimeError,)
    return (JsException,)


def teks_jam(i):
    """'23.59' (TUGAS) atau '08.00-10.30' (KULIAH yang punya end_dttm)."""
    w = waktu_mulai(i)
    if not w:
        return "--.--"
    hasil = fmt_jam(w.strftime("%H:%M"))
    selesai = baca_waktu(i.get("end_dttm"))
    if i.get("agenda_typ") == "KULIAH" and selesai:
        hasil += "\u2013" + fmt_jam(selesai.strftime("%H:%M"))
    return hasil


def baca_creator():
    try:
        return window.localStorage.getItem(CONFIG["CREATOR_KEY"]) or ""
    except _browser_exception_types() as exc:
        warnings.warn(
            f"Could not read creator from localStorage: {exc}",
            RuntimeWarning,
            stacklevel=2,
        )
        return ""


def simpan_creator(nama):
    try:
        window.localStorage.setItem(CONFIG["CREATOR_KEY"], nama)
    except _browser_exception_types() as exc:
        warnings.warn(
            f"Could not save creator to localStorage: {exc}",
            RuntimeWarning,
            stacklevel=2,
        )


# ============ 3. API ============
async def api_courses():
    """GET /courses -> daftar mata kuliah."""
    r = await pyfetch(
        f"{CONFIG['API_BASE']}/courses", headers={"Accept": "application/json"}
    )
    if not r.ok:
        raise RuntimeError(f"courses request failed ({r.status})")
    payload = await r.json()
    if not isinstance(payload, dict):
        raise TypeError("courses response has an invalid data field")
    data = payload.get("data")
    if not isinstance(data, list):
        raise TypeError("courses response has an invalid data field")
    return data


async def api_bulan(y, mo):
    """GET /calendar/month -> daftar tanggal ('YYYY-MM-DD') yang punya agenda."""
    r = await pyfetch(
        f"{CONFIG['API_BASE']}/calendar/month?year={y}&month={mo}",
        headers={"Accept": "application/json"},
    )
    if not r.ok:
        raise RuntimeError(f"month request failed ({r.status})")
    payload = await r.json()
    if not isinstance(payload, dict):
        raise TypeError("month response has an invalid data field")
    data = payload.get("data")
    if not isinstance(data, list):
        raise TypeError("month response has an invalid data field")
    return data


async def api_hari(tanggal_key):
    """GET /calendar/day?date= -> daftar Agenda pada tanggal itu."""
    r = await pyfetch(
        f"{CONFIG['API_BASE']}/calendar/day?date={tanggal_key}",
        headers={"Accept": "application/json"},
    )
    if not r.ok:
        raise RuntimeError(f"day request failed ({r.status})")
    payload = await r.json()
    if not isinstance(payload, dict):
        raise TypeError("day response has an invalid data field")
    data = payload.get("data")
    if not isinstance(data, list):
        raise TypeError("day response has an invalid data field")
    return data


async def api_buat(payload):
    """POST /agendas -> Agenda yang dibuat (response 201)."""
    r = await pyfetch(
        f"{CONFIG['API_BASE']}/agendas",
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        body=json.dumps(payload),
    )
    if r.status != 201:
        raise RuntimeError(f"create request failed ({r.status})")
    payload = await r.json()
    if not isinstance(payload, dict):
        raise TypeError("create response has an invalid data field")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise TypeError("create response has an invalid data field")
    return data


async def api_hapus(agenda_id):
    """DELETE /agendas/{agenda_id} -> {"data": {"deleted": true}}."""
    r = await pyfetch(
        f"{CONFIG['API_BASE']}/agendas/{agenda_id}",
        method="DELETE",
        headers={"Accept": "application/json"},
    )
    if not r.ok:
        raise RuntimeError(f"remove request failed ({r.status})")
    data = (await r.json()).get("data")
    if not isinstance(data, dict) or data.get("deleted") is not True:
        raise RuntimeError("remove response did not confirm deletion")


# ============ 4. STATE ============
T0 = hari_ini()
KOLOM_FORM = (
    "title",
    "course_id",
    "time",
    "ends",
    "class_loc",
    "description",
    "creator",
)


def form_kosong():
    f = {k: "" for k in KOLOM_FORM}
    f["creator"] = baca_creator()  # nama pembuat diingat di localStorage
    return f


S = {
    "y": T0.year,
    "mo": T0.month,  # bulan yang ditampilkan (1-12)
    "sel": key_of(T0),  # tanggal terpilih
    "courses": [],
    "load_courses": True,
    "err_courses": False,
    "marks": set(),  # tanggal bulan ini yang punya agenda (dari /calendar/month)
    "items": [],  # agenda pada tanggal terpilih (dari /calendar/day)
    "load_month": True,
    "load_day": True,
    "err_month": False,
    "err_day": False,
    "saving": False,
    "req_b": 0,
    "req_h": 0,
    "ftype": "TUGAS",
    "f": form_kosong(),
    "fe": {},  # fe = pesan error per kolom
    "confirm": None,
    "focus": None,
}


def bangun_payload(ftype, f, tanggal_key):
    """Validasi form -> (errors, payload). payload hanya berisi key yang dikenal API."""
    kul, e = ftype == "KULIAH", {}
    mulai = validasi_jam(f["time"])
    selesai = validasi_jam(f["ends"]) if f["ends"].strip() else None

    if not f["title"].strip():
        e["title"] = "Wajib diisi."
    if not f["time"].strip():
        e["time"] = "Jam wajib diisi."
    elif not mulai:
        e["time"] = "Format jam salah. Contoh: 08.00 atau 13.30."
    if kul:
        if not f["class_loc"].strip():
            e["class_loc"] = "Ruangan wajib diisi."
        if f["ends"].strip():
            if not selesai:
                e["ends"] = "Format jam salah. Contoh: 10.30."
            elif mulai and selesai < mulai:
                e["ends"] = "Jam selesai tidak boleh lebih awal dari jam mulai."
    if not f["creator"].strip():
        e["creator"] = "Nama wajib diisi."
    if e:
        return e, None

    p = {
        "agenda_typ": ftype,
        "title": f["title"].strip(),
        "description": f["description"].strip() or None,
    }
    if kul:
        p["start_dttm"] = buat_iso(tanggal_key, mulai)
        if selesai:
            p["end_dttm"] = buat_iso(tanggal_key, selesai)
        p["class_loc"] = f["class_loc"].strip()
    else:
        p["deadline_dttm"] = buat_iso(tanggal_key, mulai)
    if f["course_id"]:
        p["course_id"] = int(f["course_id"])
    p["creator"] = f["creator"].strip()
    return {}, p


# ============ 5. TAMPILAN ============
def toast(pesan):
    el = document.createElement("div")
    el.className = "toast"
    el.innerHTML = f'<span>{esc(pesan)}</span><button aria-label="Tutup notifikasi">\u00d7</button>'
    el.querySelector("button").onclick = create_proxy(lambda ev: el.remove())
    q("#toasts").appendChild(el)

    async def hilang():
        await asyncio.sleep(4.5)
        el.remove()

    asyncio.ensure_future(hilang())


def field(label, key, attrs=""):
    e = S["fe"].get(key)
    invalid = ' aria-invalid="true"' if e else ""
    pesan = f'<div class="er" role="alert">{esc(e)}</div>' if e else ""
    return (
        f'<label class="f">{label}<input class="in" data-field="{key}" '
        f'value="{esc(S["f"][key])}"{attrs}{invalid}>{pesan}</label>'
    )


def field_course():
    pilihan = '<option value="">(Tanpa mata kuliah)</option>'
    for course in S["courses"]:
        course_id = course["course_id"]
        pilih = " selected" if str(course_id) == S["f"]["course_id"] else ""
        pilihan += (
            f'<option value="{course_id}"{pilih}>'
            f"{esc(course['course_code'])} \u2013 {esc(course['course_name'])}</option>"
        )
    notice = ""
    if S["load_courses"]:
        notice = '<span class="t">Memuat daftar mata kuliah\u2026</span>'
    elif S["err_courses"]:
        notice = (
            '<span class="er" role="alert">Daftar mata kuliah gagal dimuat. '
            '<button class="b sm" data-act="reload">Coba lagi</button></span>'
        )
    return (
        f'<label class="f">Mata kuliah (opsional)<select class="in" data-field="course_id">'
        f"{pilihan}</select>{notice}</label>"
    )


def agenda_row(i):
    is_t = i["agenda_typ"] == "TUGAS"
    bagian = []
    mk = " \u2013 ".join(x for x in (i.get("course_code"), i.get("course_name")) if x)
    if mk:
        bagian.append(esc(mk))
    if not is_t and i.get("class_loc"):
        bagian.append(esc(i["class_loc"]))
    if i.get("description"):
        bagian.append(esc(i["description"]))
    if i.get("creator"):
        bagian.append("oleh " + esc(i["creator"]))
    detail = " \u00b7 ".join(bagian)
    return (
        f'<div class="rw"><span class="badge {"warn" if is_t else "kul"}">{"Tugas" if is_t else "Kuliah"}</span>'
        f'<div class="tm"><b>{teks_jam(i)}</b><span class="t">WIB</span></div>'
        f'<div class="grow"><b>{esc(i["title"])}</b><div class="t">{detail}</div></div>'
        f'<button class="b" data-act="askItem" data-id="{esc(i["agenda_id"])}" '
        f'aria-label="Hapus {esc(i["title"])}">Hapus</button></div>'
    )


def view_kalender():
    tk = key_of(hari_ini())
    y, mo = S["y"], S["mo"]
    lead, hari_dlm_bulan = calendar.monthrange(y, mo)  # lead: Senin = 0
    sel_label = label_panjang(parse_key(S["sel"]))

    cells = '<span class="cl void" aria-hidden="true"></span>' * lead
    for d in range(1, hari_dlm_bulan + 1):
        k = f"{y}-{mo:02d}-{d:02d}"
        ada = k in S["marks"]
        dipilih = k == S["sel"]
        kelas = (
            "cl"
            + (" sel" if dipilih else "")
            + (" today" if k == tk and not dipilih else "")
        )
        cur = ' aria-current="date"' if k == tk else ""
        aria = f"{d} {NAMA_BULAN[mo - 1]} {y}" + (", ada agenda" if ada else "")
        cells += (
            f'<button class="{kelas}" data-act="pick" data-k="{k}" '
            f'aria-pressed="{str(dipilih).lower()}"{cur} aria-label="{aria}">'
            f'<span>{d}</span><span class="dots"><i class="k{" on" if ada else ""}"></i></span></button>'
        )

    if S["err_month"]:
        catatan = (
            '<div class="t" style="margin-top:8px">Penanda tanggal gagal dimuat. '
            '<button class="b sm" data-act="reload">Coba lagi</button></div>'
        )
    else:
        catatan = ""

    todays = sorted(S["items"], key=lambda i: waktu_mulai(i) or AKHIR)
    if S["load_day"]:
        rows = '<div class="t empty">Memuat agenda\u2026</div>'
    elif S["err_day"]:
        rows = (
            '<div class="empty"><b>Agenda gagal dimuat.</b><div class="t">Periksa koneksi, lalu coba lagi.</div>'
            '<button class="b sm" style="margin-top:8px" data-act="reload">Coba lagi</button></div>'
        )
    elif not todays:
        rows = (
            '<div class="empty"><b>Belum ada agenda di tanggal ini.</b>'
            '<div class="t">Tambahkan tugas atau jadwal kuliah lewat formulir di bawah.</div></div>'
        )
    else:
        rows = "".join(agenda_row(i) for i in todays)

    kul = S["ftype"] == "KULIAH"
    dow = "".join(f'<div class="dow">{x}</div>' for x in HARI_SINGKAT)
    bantuan = (
        "Jadwal kuliah dibuat untuk tanggal yang dipilih saja (tidak berulang). Jam selesai boleh dikosongkan."
        if kul
        else "Tugas dibuat dengan tenggat pada tanggal yang dipilih."
    )
    kolom = field("Nama kuliah" if kul else "Nama tugas", "title")
    kolom += field_course()
    kolom += field(
        "Jam mulai (WIB, contoh 08.00)" if kul else "Jam tenggat (WIB, contoh 23.59)",
        "time",
        ' placeholder="08.00" inputmode="numeric"',
    )
    if kul:
        kolom += field(
            "Jam selesai (opsional)", "ends", ' placeholder="10.30" inputmode="numeric"'
        )
        kolom += field("Ruangan", "class_loc")
    kolom += field("Catatan (opsional)", "description")
    kolom += field("Nama kamu (pembuat agenda)", "creator", ' autocomplete="name"')
    tombol = "Menyimpan\u2026" if S["saving"] else "Simpan"
    disabled = " disabled" if S["saving"] else ""

    return (
        '<div><div class="eb">Jadwal dan tugas</div><h1>Kalender</h1></div>'
        '<div class="c"><div class="nav-bulan">'
        '<button class="b" aria-label="Bulan sebelumnya" data-act="prev">\u2039</button>'
        f"<strong>{NAMA_BULAN[mo - 1]} {y}</strong>"
        '<button class="b" aria-label="Bulan berikutnya" data-act="next">\u203a</button></div>'
        f'<div class="cal" style="margin-bottom:6px" aria-hidden="true">{dow}</div>'
        f'<div class="cal">{cells}</div>'
        '<div class="t legend"><span><i style="background:var(--navy)"></i>Ada agenda</span></div>'
        f"{catatan}</div>"
        f'<div class="c"><h2 id="agenda-title" tabindex="-1">Agenda {sel_label}</h2>{rows}</div>'
        f'<div class="c"><h2>Tambah ke {sel_label}</h2>'
        '<div class="chips">'
        f'<button class="b chip{"" if kul else " on"}" data-act="ftype" data-v="TUGAS" aria-pressed="{str(not kul).lower()}">Tugas</button>'
        f'<button class="b chip{" on" if kul else ""}" data-act="ftype" data-v="KULIAH" aria-pressed="{str(kul).lower()}">Jadwal kuliah</button></div>'
        f'<div class="two" style="margin-top:12px">{kolom}</div>'
        f'<div class="t" style="margin-top:10px">{bantuan}</div>'
        f'<button class="b pr" style="margin-top:12px" data-act="saveItem"{disabled}>{tombol}</button></div>'
    )


def render():
    q("#app").innerHTML = view_kalender()
    m = q("#modal")
    if S["confirm"]:
        q("#dt").textContent = S["confirm"]["title"]
        q("#dm").textContent = S["confirm"]["msg"]
        m.classList.add("show")
        m.setAttribute("aria-hidden", "false")
        q("#cancelBtn").focus()
    else:
        m.classList.remove("show")
        m.setAttribute("aria-hidden", "true")
        if S["focus"]:
            el = q(S["focus"])
            if el:
                el.focus()
    S["focus"] = None


# ============ 6. AKSI ============
async def muat_bulan():
    """Ambil penanda tanggal (yang punya agenda) untuk bulan yang ditampilkan."""
    S["req_b"] += 1
    nomor = S["req_b"]
    S["load_month"], S["err_month"] = True, False
    try:
        hasil = await api_bulan(S["y"], S["mo"])
        if nomor != S["req_b"]:
            return  # sudah pindah bulan lagi; abaikan hasil lama
        S["marks"] = set(hasil)
    except _browser_exception_types() + (RuntimeError, TypeError, ValueError) as exc:
        warnings.warn(
            f"Could not load calendar month: {exc}", RuntimeWarning, stacklevel=2
        )
        if nomor != S["req_b"]:
            return
        S["marks"], S["err_month"] = set(), True
    S["load_month"] = False
    render()


async def muat_courses():
    S["load_courses"], S["err_courses"] = True, False
    try:
        S["courses"] = await api_courses()
    except _browser_exception_types() + (RuntimeError, TypeError, ValueError) as exc:
        warnings.warn(f"Could not load courses: {exc}", RuntimeWarning, stacklevel=2)
        S["courses"], S["err_courses"] = [], True
    S["load_courses"] = False
    render()


async def muat_hari():
    """Ambil daftar agenda untuk tanggal terpilih."""
    S["req_h"] += 1
    nomor = S["req_h"]
    S["load_day"], S["err_day"] = True, False
    render()
    try:
        hasil = await api_hari(S["sel"])
        if nomor != S["req_h"]:
            return  # sudah pindah tanggal lagi; abaikan hasil lama
        S["items"] = hasil
    except _browser_exception_types() + (RuntimeError, TypeError, ValueError) as exc:
        warnings.warn(
            f"Could not load calendar day: {exc}", RuntimeWarning, stacklevel=2
        )
        if nomor != S["req_h"]:
            return
        S["items"], S["err_day"] = [], True
    S["load_day"] = False
    render()


async def muat_semua(fokus=None):
    await asyncio.gather(muat_courses(), muat_bulan(), muat_hari())
    S["focus"] = fokus
    render()


def pindah_bulan(n, fokus):
    idx = S["y"] * 12 + (S["mo"] - 1) + n
    S["y"], bulan0 = divmod(idx, 12)
    S["mo"] = bulan0 + 1
    S["sel"] = (
        key_of(T0)
        if (S["y"], S["mo"]) == (T0.year, T0.month)
        else key_of(date(S["y"], S["mo"], 1))
    )
    S["fe"], S["marks"], S["items"] = {}, set(), []
    S["load_month"] = S["load_day"] = True
    S["focus"] = fokus
    return muat_semua(fokus)


def aksi_prev(el):
    return pindah_bulan(-1, '[data-act="prev"]')


def aksi_next(el):
    return pindah_bulan(1, '[data-act="next"]')


async def _pilih_hari(fokus):
    await muat_hari()
    S["focus"] = fokus
    render()


def aksi_pick(el):
    S["sel"] = el.dataset.k
    S["fe"], S["items"], S["load_day"] = {}, [], True
    fokus = f'[data-act="pick"][data-k="{el.dataset.k}"]'
    S["focus"] = fokus
    return _pilih_hari(fokus)


def aksi_ftype(el):
    S["ftype"] = el.dataset.v
    S["fe"] = {}
    S["focus"] = f'[data-act="ftype"][data-v="{el.dataset.v}"]'


def aksi_reload(el):
    return muat_semua()


def aksi_save(el):
    if S["saving"]:
        return
    e, payload = bangun_payload(S["ftype"], S["f"], S["sel"])
    if e:
        S["fe"] = e
        S["focus"] = '.in[aria-invalid="true"]'
        return
    S["saving"], S["fe"] = True, {}
    return _kirim(payload)  # jalan setelah tampilan "Menyimpan..." muncul


async def _kirim(payload):
    kul = payload["agenda_typ"] == "KULIAH"
    try:
        saved = await api_buat(payload)
        simpan_creator(payload["creator"])
        d = tanggal_item(saved)
        if d and d.startswith(f"{S['y']}-{S['mo']:02d}-"):
            S["marks"].add(d)
            if d == S["sel"]:
                S["items"].append(saved)
        S["f"] = form_kosong()
        toast(f'{"Jadwal kuliah" if kul else "Tugas"} "{saved["title"]}" disimpan.')
        S["focus"] = '[data-field="title"]'
    except _browser_exception_types() + (
        RuntimeError,
        TypeError,
        ValueError,
        KeyError,
    ) as exc:
        warnings.warn(f"Could not save agenda: {exc}", RuntimeWarning, stacklevel=2)
        toast("Gagal menyimpan. Periksa koneksi, lalu coba lagi.")
    S["saving"] = False


def aksi_ask(el):
    i = cari_item(S["items"], el.dataset.id)
    if not i:
        return
    is_t = i["agenda_typ"] == "TUGAS"
    S["confirm"] = {
        "id": i["agenda_id"],
        "title": "Hapus " + ("tugas" if is_t else "jadwal kuliah") + "?",
        "msg": f'{"Tugas" if is_t else "Jadwal kuliah"} "{i["title"]}" akan dihapus dari kalender dan pengingat.',
    }


def aksi_cancel(el=None):
    if S["confirm"]:
        S["focus"] = f'[data-act="askItem"][data-id="{S["confirm"]["id"]}"]'
    S["confirm"] = None


def aksi_do_del(el):
    c = S["confirm"]
    if not c:
        return
    S["confirm"] = None
    return _hapus(c["id"])


async def _hapus(agenda_id):
    try:
        await api_hapus(agenda_id)
        S["items"] = [i for i in S["items"] if str(i["agenda_id"]) != str(agenda_id)]
        if not S["items"]:
            S["marks"].discard(S["sel"])
        toast("Berhasil dihapus")
        S["focus"] = "#agenda-title"
    except _browser_exception_types() + (RuntimeError, TypeError, ValueError) as exc:
        warnings.warn(f"Could not delete agenda: {exc}", RuntimeWarning, stacklevel=2)
        toast("Gagal menghapus. Coba lagi.")


AKSI = {
    "prev": aksi_prev,
    "next": aksi_next,
    "pick": aksi_pick,
    "ftype": aksi_ftype,
    "reload": aksi_reload,
    "saveItem": aksi_save,
    "askItem": aksi_ask,
    "cancelDel": aksi_cancel,
    "doDel": aksi_do_del,
}


# ============ 7. EVENT ============
async def _selesai(coro):
    await coro
    render()


def on_click(ev):
    el = ev.target.closest("[data-act]")
    if el is None or el.disabled:
        return
    fn = AKSI.get(el.dataset.act)
    if fn is None:
        return
    hasil = fn(el)
    render()
    if asyncio.iscoroutine(hasil):
        asyncio.ensure_future(_selesai(hasil))


def on_input(ev):
    kolom = getattr(ev.target.dataset, "field", None) if ev.target.dataset else None
    if kolom in S["f"]:
        S["f"][kolom] = ev.target.value


def on_keydown(ev):
    if not S["confirm"]:
        return
    if ev.key == "Escape":
        aksi_cancel()
        render()
    elif ev.key == "Tab":  # fokus tetap di dalam dialog
        tombol = document.querySelectorAll("#modal button")
        pertama, terakhir = tombol.item(0), tombol.item(tombol.length - 1)
        if ev.shiftKey and document.activeElement == pertama:
            ev.preventDefault()
            terakhir.focus()
        elif not ev.shiftKey and document.activeElement == terakhir:
            ev.preventDefault()
            pertama.focus()


# ============ 8. MULAI ============
document.addEventListener("click", create_proxy(on_click))
document.addEventListener("input", create_proxy(on_input))
document.addEventListener("keydown", create_proxy(on_keydown))


def _warn_service_worker_error(error):
    warnings.warn(
        f"Service Worker registration failed: {error}",
        RuntimeWarning,
        stacklevel=2,
    )


try:  # hanya jalan di HTTPS / localhost
    if hasattr(window.navigator, "serviceWorker"):
        window.navigator.serviceWorker.register("sw.js").catch(
            create_proxy(_warn_service_worker_error)
        )
except _browser_exception_types() + (RuntimeError,) as exc:
    _warn_service_worker_error(exc)

asyncio.ensure_future(muat_semua())
