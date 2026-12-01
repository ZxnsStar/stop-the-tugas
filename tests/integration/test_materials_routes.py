"""Materials route tests using an injected in-memory repository."""

import io

import pytest

from app.services.materials_service import Material, MaterialFile

PDF_BYTES = b"%PDF-1.4 sample PDF"


class FakeMaterialsRepository:
    def __init__(self) -> None:
        self.materials: dict[str, Material] = {}
        self.contents: dict[str, bytes] = {}

    def create_material(
        self,
        *,
        course_label: str,
        title: str,
        creator: str,
        file_name: str,
        content_type: str,
        size_bytes: int,
        content: bytes,
    ) -> Material:
        material = Material(
            id="3",
            course_label=course_label,
            title=title,
            creator=creator,
            file_name=file_name,
            content_type=content_type,
            size_bytes=size_bytes,
            storage_key="materials/3",
        )
        self.materials[material.id] = material
        self.contents[material.id] = content
        return material

    def list_materials(self, course_label: str | None = None) -> list[Material]:
        materials = list(self.materials.values())
        if course_label:
            materials = [
                material
                for material in materials
                if material.course_label == course_label
            ]
        return materials

    def get_material(self, material_id: str) -> Material | None:
        return self.materials.get(material_id)

    def get_material_file(self, material_id: str) -> MaterialFile | None:
        material = self.materials.get(material_id)
        content = self.contents.get(material_id)
        if material is None or content is None:
            return None
        return MaterialFile(material.file_name, content)

    def delete_material(self, material_id: str) -> bool:
        if material_id not in self.materials:
            return False
        del self.materials[material_id]
        del self.contents[material_id]
        return True


@pytest.fixture()
def repository(app):
    repo = FakeMaterialsRepository()
    app.extensions["materials_repository"] = repo
    return repo


def _form(**overrides):
    data = {
        "file": (io.BytesIO(PDF_BYTES), "catatan.pdf"),
        "title": "Catatan Basis Data",
        "course": "Basis Data",
        "creator": "Andi",
    }
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}


def test_list_materials_filters_by_course(client, repository):
    repository.create_material(
        course_label="Basis Data",
        title="Catatan",
        creator="Andi",
        file_name="catatan.pdf",
        content_type="application/pdf",
        size_bytes=len(PDF_BYTES),
        content=PDF_BYTES,
    )

    response = client.get("/api/materials?course=Basis%20Data")

    assert response.status_code == 200
    assert response.get_json()["materials"][0]["course_label"] == "Basis Data"


def test_create_material_validates_and_persists_pdf(client, repository):
    response = client.post(
        "/api/materials", data=_form(), content_type="multipart/form-data"
    )

    assert response.status_code == 201
    assert response.get_json()["id"] == "3"
    assert repository.contents["3"] == PDF_BYTES


def test_create_material_without_file_returns_400(client, repository):
    response = client.post(
        "/api/materials", data=_form(file=None), content_type="multipart/form-data"
    )

    assert response.status_code == 400


@pytest.mark.parametrize("missing", ["title", "course", "creator"])
def test_create_material_missing_metadata_returns_400(client, repository, missing):
    response = client.post(
        "/api/materials",
        data=_form(**{missing: ""}),
        content_type="multipart/form-data",
    )

    assert response.status_code == 400


def test_create_material_validation_error_returns_400(client, repository):
    response = client.post(
        "/api/materials",
        data=_form(file=(io.BytesIO(b"not PDF"), "wrong.pdf")),
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert "PDF" in response.get_json()["error"]


def test_create_material_too_large_returns_413(app, client, repository):
    app.config["MAX_CONTENT_LENGTH"] = 10

    response = client.post(
        "/api/materials", data=_form(), content_type="multipart/form-data"
    )

    assert response.status_code == 413
    assert "10 MB" in response.get_json()["error"]


def test_get_material_file_supports_preview_and_download(client, repository):
    repository.create_material(
        course_label="Basis Data",
        title="Catatan",
        creator="Andi",
        file_name="catatan.pdf",
        content_type="application/pdf",
        size_bytes=len(PDF_BYTES),
        content=PDF_BYTES,
    )

    preview = client.get("/api/materials/3/file")
    download = client.get("/api/materials/3/file?download=1")

    assert preview.status_code == 200
    assert preview.mimetype == "application/pdf"
    assert preview.data == PDF_BYTES
    assert "attachment" not in preview.headers.get("Content-Disposition", "")
    assert "attachment" in download.headers["Content-Disposition"]
    assert "catatan.pdf" in download.headers["Content-Disposition"]


def test_get_material_file_returns_404_when_missing(client, repository):
    response = client.get("/api/materials/999/file")

    assert response.status_code == 404


def test_delete_material_returns_success_then_not_found(client, repository):
    repository.create_material(
        course_label="Basis Data",
        title="Catatan",
        creator="Andi",
        file_name="catatan.pdf",
        content_type="application/pdf",
        size_bytes=len(PDF_BYTES),
        content=PDF_BYTES,
    )

    deleted = client.delete("/api/materials/3")
    missing = client.delete("/api/materials/3")

    assert deleted.status_code == 200
    assert missing.status_code == 404


@pytest.mark.parametrize("method", ["put", "patch"])
def test_materials_have_no_update_endpoint(client, method):
    response = getattr(client, method)("/api/materials/1", json={"title": "Baru"})

    assert response.status_code == 405
<<<<<<< HEAD


def test_material_routes_report_missing_repository(app):
    client = app.test_client()

    response = client.get("/api/materials")

    assert response.status_code == 503
    assert "repository" in response.get_json()["error"].lower()
=======
>>>>>>> c48d7334d2dc198df493b29d0f9b9f4586c19c6a
