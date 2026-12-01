# Stop The Tugas REST API

Dokumen ini mendefinisikan kontrak API target untuk frontend. Struktur data,
nama kolom, dan contoh seed diselaraskan dengan `schema.sql` dan `seed.sql` pada
[constellation-a2/stop-the-tugas#20](https://github.com/constellation-a2/stop-the-tugas/pull/20).

Contoh kalender di bawah menggunakan seed demo untuk Desember 2026. Nilai
`*_id` dihasilkan database dan dapat berbeda jika schema/seed dijalankan pada
database yang tidak kosong.

## Kontrak database yang digunakan

API mempertahankan nama field database untuk memudahkan penelusuran dari
request/response ke kolom PostgreSQL.

| Tabel | Kolom utama | Ketentuan |
| --- | --- | --- |
| `course` | `course_id`, `course_code`, `course_name` | `course_id` integer identity; `course_code` unik |
| `agenda` | `agenda_id`, `title`, `agenda_typ`, `description`, `start_dttm`, `end_dttm`, `deadline_dttm`, `class_loc`, `created_at`, `course_id`, `creator` | `course_id` nullable; `creator` wajib; waktu memakai `TIMESTAMPTZ` |
| `reminder` | `reminder_id`, `reminder_typ`, `scheduled_at`, `created_at`, `agenda_id`, `claimed_at` | Penghapusan agenda menghapus reminder melalui `ON DELETE CASCADE` |
| `push_subscription` | `subscription_id`, `endpoint`, `p256dh`, `auth`, `created_at` | Tidak terhubung ke akun pengguna |
| `material` | `material_id`, `title`, `file_nm`, `file_pth`, `file_sz`, `mime_type`, `uploaded_at`, `course_id`, `creator` | `file_pth` berisi path endpoint API file; objek PDF berada di S3-compatible Object Storage; `course_id` wajib; PDF saja, maksimal 10 MiB |

File PDF disimpan pada bucket privat S3-compatible dan di-stream melalui
endpoint API; Neon hanya menyimpan metadata serta `file_pth`. Response metadata
menyediakan `file_url` sebagai alias path endpoint tersebut. Migrasi
`migrations/002_material_object_storage.sql` menghapus row materi lama dan
`file_data` BYTEA, sehingga materi lama harus diunggah ulang. Cadangkan dan
tinjau database sebelum menjalankan migrasi. Tidak ada tabel pengguna, login,
atau foreign key pengguna pada MVP.

## Konvensi

- Base path kontrak: `/api/v1`.
- Request dan response memakai JSON, kecuali upload materi (`multipart/form-data`)
  dan response file PDF.
- Response JSON sukses menggunakan envelope `{"data": ...}`. Error menggunakan
  `{"error": {"code": "...", "message": "..."}}`.
- ID database bertipe integer. Timestamp dikirim sebagai ISO-8601 dengan offset
  WIB, misalnya `2026-12-10T07:15:00+07:00`.
- Data `course_code` dan `course_name` pada agenda/materi merupakan hasil join
  ke `course`; relasi yang disimpan pada tabel adalah `course_id`.
- Key `data`, `error`, `timezone`, nilai ringkasan operasi, dan `file_url`
  adalah envelope atau metadata API, bukan kolom database. Key record di
  dalamnya memakai nama kolom schema, kecuali nilai joined course yang tetap
  memakai nama kolom tabel `course`. Bytes file hanya dikirim melalui endpoint
  PDF dan tidak pernah dimasukkan ke JSON.
- Endpoint yang memerlukan database, object storage, atau Web Push mengembalikan
  `503 service_unavailable` bila integrasi yang diperlukan belum dikonfigurasi.
  Web Push dispatch tetap unavailable sampai adapter delivery tersedia.

## 1. Mata kuliah

### Daftar mata kuliah

`GET /api/v1/courses`

Mengembalikan daftar mata kuliah untuk dropdown bersama kalender dan materi.

Response `200` (contoh dari `seed.sql`, pada database kosong):

```json
{
  "data": [
    {"course_id": 1, "course_code": "SVRI261101", "course_name": "Matematika Diskrit"},
    {"course_id": 2, "course_code": "SVRI261102", "course_name": "Pemrograman Komputer"},
    {"course_id": 3, "course_code": "SVRI261103", "course_name": "Komunikasi Data"},
    {"course_id": 4, "course_code": "SVRI261104", "course_name": "Teknik Telekomunikasi"},
    {"course_id": 5, "course_code": "SVRI261105", "course_name": "Basis Data"},
    {"course_id": 6, "course_code": "SVRI261106", "course_name": "Praktikum Pemrograman Komputer"},
    {"course_id": 7, "course_code": "SVRI261107", "course_name": "Praktikum Teknik Komputer"},
    {"course_id": 8, "course_code": "SVRI261108", "course_name": "Praktikum Pendukung Infrastruktur Digital"},
    {"course_id": 9, "course_code": "SVRI261109", "course_name": "Literasi Kesehatan"},
    {"course_id": 10, "course_code": "SVRI261110", "course_name": "Humaniora Digital"}
  ]
}
```

Nilai `course_id` di atas mengasumsikan database kosong saat seed dijalankan.
Frontend sebaiknya memakai ID dari response, bukan mengasumsikan urutan ID.

## 2. Reminder dan Web Push

Jadwal reminder:

- `TUGAS`: `H-7`, `H-3`, dan `H-1`; interval yang sudah lewat dilewati.
- `KULIAH`: `H-1 19:00` WIB dan `H-30M` sebelum `start_dttm`.
- Seed PR #20 membuat reminder `H-30M` untuk agenda kuliah yang memiliki
  `start_dttm`; dispatch normal tetap harus mengikuti seluruh aturan di atas.
- Claim cron memakai `claimed_at` dan `FOR UPDATE SKIP LOCKED`.

### Mendapatkan VAPID public key

`GET /api/v1/reminders/vapid-public-key`

Response `200`:

```json
{
  "data": {
    "public_key": "BASE64URL_VAPID_PUBLIC_KEY"
  }
}
```

Public key bukan kolom tabel. Private key tidak pernah dikirim ke client.
Jika VAPID belum dikonfigurasi, response `503 service_unavailable`.

### Menyimpan Web Push subscription

`PUT /api/v1/reminders/subscriptions`

Request:

```json
{
  "endpoint": "https://push.example/subscription",
  "p256dh": "CLIENT_PUBLIC_KEY",
  "auth": "CLIENT_AUTH_SECRET"
}
```

| Field request | Kolom database | Tipe | Wajib |
| --- | --- | --- | --- |
| `endpoint` | `push_subscription.endpoint` | string | Ya |
| `p256dh` | `push_subscription.p256dh` | string | Ya |
| `auth` | `push_subscription.auth` | string | Ya |

`expirationTime` tidak disimpan karena tidak ada kolom tersebut pada
`push_subscription`.

Response `201`:

```json
{
  "data": {
    "subscription_id": 1,
    "endpoint": "https://push.example/subscription",
    "created_at": "2026-11-29T14:00:00+07:00"
  }
}
```

Seed demo tidak membuat subscription; data endpoint dan key berasal dari
browser saat pengguna mengaktifkan notifikasi.

### Menghapus Web Push subscription

`DELETE /api/v1/reminders/subscriptions`

Request:

```json
{
  "endpoint": "https://push.example/subscription"
}
```

Response `200`:

```json
{
  "data": {
    "deleted": true
  }
}
```

### Menjalankan dispatch pengingat

`POST /api/v1/reminders/dispatch`

Header: `Authorization: Bearer <CRON_SECRET>`.

Response `200` (contoh ringkasan):

```json
{
  "data": {
    "claimed": 12,
    "sent": 11,
    "failed": 1
  }
}
```

`claimed`, `sent`, dan `failed` adalah jumlah hasil proses, bukan kolom tabel.
Kegagalan satu delivery tidak boleh menghentikan pemrosesan reminder lain.

## 3. Kalender dan agenda

Tabel `agenda` memakai `agenda_typ` bernilai `TUGAS` atau `KULIAH`.
`course_id` opsional sesuai schema. `creator` wajib.

Nama pembuat agenda menggunakan key JSON `creator` bertipe `string`, sesuai
kolom wajib `agenda.creator` pada schema. Frontend meminta pengguna mengisi
nama ini (misalnya dari input atau `localStorage`); tidak ada login/account.
Key yang sama dikirim saat membuat agenda dan dikembalikan pada response detail
harian maupun response pembuatan. Jangan gunakan alias `created_by` atau
`author_name` karena bukan nama kolom pada schema.

- `TUGAS` memakai `deadline_dttm`; `start_dttm`, `end_dttm`, dan `class_loc`
  dapat bernilai `null`.
- `KULIAH` memakai `start_dttm`, opsional `end_dttm`, dan `class_loc`.
- `end_dttm` tidak boleh lebih awal daripada `start_dttm`.
- Response agenda boleh menambahkan `course_code` dan `course_name` dari join;
  nilai yang disimpan di `agenda` tetap `course_id`.

### Penanda tanggal bulanan

`GET /api/v1/calendar/month?year=2026&month=12`

Query `year` dan `month` dikirim sebagai integer; `year` harus 1-9999 dan
`month` 1-12.

Response `200` dari agenda berwaktu pada seed:

```json
{
  "data": [
    "2026-12-07",
    "2026-12-08",
    "2026-12-09",
    "2026-12-10"
  ],
  "timezone": "Asia/Jakarta"
}
```

Dua row seed `KULIAH` tanpa waktu mulai tidak menandai tanggal pada kalender.

### Agenda harian

`GET /api/v1/calendar/day?date=2026-12-10`

Response `200` (contoh: tiga jadwal dari seed):

```json
{
  "data": [
    {
      "agenda_id": 2,
      "agenda_typ": "KULIAH",
      "title": "Kuliah Pemrograman Komputer",
      "description": null,
      "start_dttm": "2026-12-10T07:15:00+07:00",
      "end_dttm": "2026-12-10T08:55:00+07:00",
      "deadline_dttm": null,
      "class_loc": "HU 209",
      "created_at": "2026-11-29T14:00:00+07:00",
      "course_id": 2,
      "course_code": "SVRI261102",
      "course_name": "Pemrograman Komputer",
      "creator": "Seed"
    },
    {
      "agenda_id": 5,
      "agenda_typ": "KULIAH",
      "title": "Kuliah Basis Data",
      "description": null,
      "start_dttm": "2026-12-10T09:15:00+07:00",
      "end_dttm": "2026-12-10T10:55:00+07:00",
      "deadline_dttm": null,
      "class_loc": "HU 208",
      "created_at": "2026-11-29T14:00:00+07:00",
      "course_id": 5,
      "course_code": "SVRI261105",
      "course_name": "Basis Data",
      "creator": "Seed"
    },
    {
      "agenda_id": 3,
      "agenda_typ": "KULIAH",
      "title": "Kuliah Komunikasi Data",
      "description": null,
      "start_dttm": "2026-12-10T12:15:00+07:00",
      "end_dttm": "2026-12-10T13:55:00+07:00",
      "deadline_dttm": null,
      "class_loc": "CU 204",
      "created_at": "2026-11-29T14:00:00+07:00",
      "course_id": 3,
      "course_code": "SVRI261103",
      "course_name": "Komunikasi Data",
      "creator": "Seed"
    }
  ],
  "timezone": "Asia/Jakarta"
}
```

Angka `agenda_id` dan waktu `created_at` hanya ilustrasi; kolom ID memakai
identity dan `created_at` memakai `DEFAULT now()`. Jika tidak ada agenda untuk
tanggal tersebut, `data` berupa array kosong dan response tetap menyertakan
`timezone`.

### Membuat tugas

`POST /api/v1/agendas`

Request:

```json
{
  "agenda_typ": "TUGAS",
  "title": "Laporan praktikum",
  "description": "Kumpulkan melalui LMS",
  "deadline_dttm": "2026-12-15T23:59:00+07:00",
  "course_id": 5,
  "creator": "Ari"
}
```

Response `201`:

```json
{
  "data": {
    "agenda_id": 11,
    "agenda_typ": "TUGAS",
    "title": "Laporan praktikum",
    "description": "Kumpulkan melalui LMS",
    "start_dttm": null,
    "end_dttm": null,
    "deadline_dttm": "2026-12-15T23:59:00+07:00",
    "class_loc": null,
    "created_at": "2026-11-29T14:00:00+07:00",
    "course_id": 5,
    "course_code": "SVRI261105",
    "course_name": "Basis Data",
    "creator": "Ari"
  }
}
```

`course_id` boleh dihilangkan atau `null`. Response menggunakan `null` untuk
kolom agenda yang tidak berlaku. `agenda_id: 11` mengasumsikan seed dijalankan
sekali pada database kosong.

### Membuat jadwal kuliah

`POST /api/v1/agendas`

Request:

```json
{
  "agenda_typ": "KULIAH",
  "title": "Kuliah Basis Data",
  "description": null,
  "start_dttm": "2026-12-11T09:15:00+07:00",
  "end_dttm": "2026-12-11T10:55:00+07:00",
  "class_loc": "HU 208",
  "course_id": 5,
  "creator": "Ari"
}
```

Response `201`: bentuk `data` mengikuti record agenda, termasuk
`agenda_id` dan `created_at` yang dibuat database. Service menyinkronkan
reminder untuk agenda baru.

Contoh response `201`:

```json
{
  "data": {
    "agenda_id": 12,
    "agenda_typ": "KULIAH",
    "title": "Kuliah Basis Data",
    "description": null,
    "start_dttm": "2026-12-11T09:15:00+07:00",
    "end_dttm": "2026-12-11T10:55:00+07:00",
    "deadline_dttm": null,
    "class_loc": "HU 208",
    "created_at": "2026-11-29T14:00:00+07:00",
    "course_id": 5,
    "course_code": "SVRI261105",
    "course_name": "Basis Data",
    "creator": "Ari"
  }
}
```

### Menghapus agenda

`DELETE /api/v1/agendas/{agenda_id}`

Path parameter `agenda_id`: integer. Frontend meminta konfirmasi sebelum
menghapus.

Response `200`:

```json
{
  "data": {
    "deleted": true
  }
}
```

Penghapusan agenda menghapus row reminder terkait melalui foreign key
`reminder.agenda_id ON DELETE CASCADE`.

## 4. Materi (CRD)

Materi hanya menyediakan Create, Read, dan Delete; tidak ada endpoint Update.
Kolom `material.course_id` wajib. File harus berekstensi `.pdf`, memiliki MIME
`application/pdf`, diawali signature `%PDF-`, dan berukuran 1-10485760 byte.
Objek PDF disimpan persisten di bucket privat S3-compatible. PostgreSQL
menyimpan path endpoint API pengambilan file dalam `file_pth`.

Metadata response menyertakan `file_pth` dan alias `file_url`, keduanya menunjuk
ke API untuk membaca PDF; file bytes tidak disertakan dalam JSON.

### Daftar materi

`GET /api/v1/materials?course_id=5`

Query `course_id` opsional dan bertipe integer.

Response `200` (contoh hasil upload; seed PR #20 tidak menambahkan materi):

```json
{
  "data": [
    {
      "material_id": 1,
      "title": "Catatan Basis Data",
      "file_nm": "catatan-basis-data.pdf",
      "file_sz": 245760,
      "mime_type": "application/pdf",
      "uploaded_at": "2026-11-29T14:00:00+07:00",
      "file_pth": "/api/v1/materials/1/file",
      "file_url": "/api/v1/materials/1/file",
      "course_id": 5,
      "course_code": "SVRI261105",
      "course_name": "Basis Data",
      "creator": "Ari"
    }
  ]
}
```

`material_id` dan `uploaded_at` pada contoh bersifat ilustratif.
Response daftar dapat berupa `{"data": []}`.

### Upload materi

`POST /api/v1/materials`

Request `multipart/form-data`:

| Field | Tipe | Wajib | Kolom / keterangan |
| --- | --- | --- | --- |
| `course_id` | integer (text) | Ya | `material.course_id`, harus merujuk ke `course.course_id` |
| `title` | string (text) | Ya | `material.title` |
| `creator` | string (text) | Ya | `material.creator`, metadata input/localStorage |
| `file` | binary | Ya | `file_nm`, `file_sz`, `mime_type`; isi file disimpan di S3-compatible Object Storage |

Response `201`:

```json
{
  "data": {
    "material_id": 1,
    "title": "Catatan Basis Data",
    "file_nm": "catatan-basis-data.pdf",
    "file_sz": 245760,
    "mime_type": "application/pdf",
    "uploaded_at": "2026-11-29T14:00:00+07:00",
    "course_id": 5,
    "course_code": "SVRI261105",
    "course_name": "Basis Data",
    "creator": "Ari",
    "file_pth": "/api/v1/materials/1/file",
    "file_url": "/api/v1/materials/1/file"
  }
}
```

### Membaca metadata atau file

- `GET /api/v1/materials/{material_id}` mengembalikan metadata Material.
- `GET /api/v1/materials/{material_id}/file` mengembalikan PDF untuk preview.
- `GET /api/v1/materials/{material_id}/file?download=1` mengunduh PDF.

Path parameter `material_id`: integer.

Contoh response `200` untuk `GET /api/v1/materials/1`:

```json
{
  "data": {
    "material_id": 1,
    "title": "Catatan Basis Data",
    "file_nm": "catatan-basis-data.pdf",
    "file_sz": 245760,
    "mime_type": "application/pdf",
    "uploaded_at": "2026-11-29T14:00:00+07:00",
    "course_id": 5,
    "course_code": "SVRI261105",
    "course_name": "Basis Data",
    "creator": "Ari",
    "file_pth": "/api/v1/materials/1/file",
    "file_url": "/api/v1/materials/1/file"
  }
}
```

Contoh response file untuk kedua endpoint `/file`:

```http
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: inline; filename="catatan-basis-data.pdf"

%PDF-... (bytes file PDF)
```

Dengan `?download=1`, `Content-Disposition` menggunakan `attachment`.

### Menghapus materi

`DELETE /api/v1/materials/{material_id}`

Frontend harus meminta konfirmasi sebelum menghapus.

Response `200`:

```json
{
  "data": {
    "deleted": true
  }
}
```

## Error

Semua error JSON menggunakan bentuk:

```json
{
  "error": {
    "code": "validation_error",
    "message": "course_id wajib merujuk ke mata kuliah yang tersedia"
  }
}
```

| HTTP | `code` | Arti |
| --- | --- | --- |
| `400` | `invalid_json` / `validation_error` / `bad_request` | JSON, field, tanggal, atau parameter tidak valid |
| `401` | `unauthorized` | Token cron tidak ada atau tidak valid |
| `404` | `not_found` | Agenda, materi, atau course tidak ditemukan |
| `405` | `method_not_allowed` | Method HTTP tidak didukung |
| `413` | `file_too_large` | Ukuran request melebihi batas upload |
| `415` | `unsupported_media_type` / `invalid_pdf` | MIME, ekstensi, atau signature file bukan PDF |
| `503` | `service_unavailable` | Database, object storage, atau adapter Web Push belum tersedia |
