from __future__ import annotations

from io import BytesIO


def pdf_file(content=b"%PDF-1.7", filename="catatan.pdf", mimetype="application/pdf"):
    return (BytesIO(content), filename, mimetype)


def test_list_materials(client, services):
    services.list_materials = lambda course_id: []

    response = client.get("/api/v1/materials?course_id=5")

    assert response.status_code == 200
    assert response.get_json() == {"data": []}


def test_upload_pdf(client, services):
    services.upload_material = lambda **payload: {
        "material_id": 1,
        "title": payload["title"],
        "file_nm": payload["file"].filename,
        "file_sz": len(payload["file"].read()),
        "mime_type": "application/pdf",
        "course_id": int(payload["course_id"]),
        "creator": payload["creator"],
    }
    stream, filename, mimetype = pdf_file()

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Catatan Basis Data",
            "creator": "Ari",
            "file": (stream, filename, mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    assert response.get_json()["data"]["file_nm"] == "catatan.pdf"


def test_upload_accepts_exact_10_mib(client, services):
    services.upload_material = lambda **payload: {"material_id": 1}
    content = b"%PDF-" + (b"0" * (10485760 - 5))
    stream, filename, mimetype = pdf_file(content)

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Batas",
            "creator": "Ari",
            "file": (stream, filename, mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201


def test_upload_rejects_over_10_mib(client):
    content = b"%PDF-" + (b"0" * (10485760 - 4))
    stream, filename, mimetype = pdf_file(content)

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Terlalu besar",
            "creator": "Ari",
            "file": (stream, filename, mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "file_too_large"


def test_upload_rejects_wrong_mime(client):
    stream, filename, _ = pdf_file(mimetype="text/plain")

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Salah MIME",
            "creator": "Ari",
            "file": (stream, filename, "text/plain"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "unsupported_media_type"


def test_upload_rejects_wrong_extension(client):
    stream, _, mimetype = pdf_file()

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Salah ekstensi",
            "creator": "Ari",
            "file": (stream, "catatan.txt", mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "invalid_pdf"


def test_upload_rejects_wrong_signature(client):
    stream, filename, mimetype = pdf_file(b"NOT-A-PDF")

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Bukan PDF",
            "creator": "Ari",
            "file": (stream, filename, mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "invalid_pdf"


def test_upload_rejects_empty_file(client):
    stream, filename, mimetype = pdf_file(b"")

    response = client.post(
        "/api/v1/materials",
        data={
            "course_id": "5",
            "title": "Kosong",
            "creator": "Ari",
            "file": (stream, filename, mimetype),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "invalid_pdf"


def test_get_material(client, services):
    services.get_material = lambda material_id: {
        "material_id": 1,
        "title": "Catatan Basis Data",
        "course_id": 5,
        "creator": "Ari",
    }

    response = client.get("/api/v1/materials/1")

    assert response.status_code == 200
    assert response.get_json()["data"]["material_id"] == 1


def test_get_material_file_inline(client, services):
    services.get_material_file = lambda material_id: (
        b"%PDF-test",
        "catatan-basis-data.pdf",
    )

    response = client.get("/api/v1/materials/1/file")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert "inline" in response.headers["Content-Disposition"]


def test_download_material_file_as_attachment(client, services):
    services.get_material_file = lambda material_id: (
        b"%PDF-test",
        "catatan-basis-data.pdf",
    )

    response = client.get("/api/v1/materials/1/file?download=1")

    assert response.status_code == 200
    assert "attachment" in response.headers["Content-Disposition"]


def test_delete_material_not_found(client, services):
    services.delete_material = lambda material_id: False

    response = client.delete("/api/v1/materials/999")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_versioned_api_errors_use_contract_envelopes(client):
    invalid_id = client.get("/api/v1/materials/not-an-integer")
    invalid_method = client.put("/api/v1/courses")

    assert invalid_id.status_code == 404
    assert invalid_id.get_json()["error"]["code"] == "not_found"
    assert invalid_method.status_code == 405
    assert invalid_method.get_json()["error"]["code"] == "method_not_allowed"
    assert invalid_method.headers["Allow"]
