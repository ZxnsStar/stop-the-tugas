from __future__ import annotations

from io import BytesIO
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.services.object_storage import (
    ObjectStorageError,
    S3ObjectStorage,
    StoredObjectNotFoundError,
)


class FakeS3Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.pdf: bytes | None = None
        self.get_error: ClientError | None = None

    def put_object(self, **kwargs: Any) -> None:
        self.calls.append(("put_object", kwargs))
        self.pdf = kwargs["Body"]

    def get_object(self, **kwargs: Any) -> dict[str, BytesIO]:
        self.calls.append(("get_object", kwargs))
        if self.get_error is not None:
            raise self.get_error
        if self.pdf is None:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.pdf)}

    def delete_object(self, **kwargs: Any) -> None:
        self.calls.append(("delete_object", kwargs))
        self.pdf = None


def test_s3_config_builds_a_client_for_a_private_bucket(monkeypatch) -> None:
    client = FakeS3Client()
    options: dict[str, Any] = {}

    def create_client(service: str, **kwargs: Any) -> FakeS3Client:
        options.update({"service": service, **kwargs})
        return client

    monkeypatch.setattr("app.services.object_storage.boto3.client", create_client)

    storage = S3ObjectStorage.from_config(
        {
            "S3_ENDPOINT_URL": "https://objects.example.test",
            "S3_BUCKET": "materials",
            "S3_REGION": "eu-central-1",
            "S3_ACCESS_KEY_ID": "access",
            "S3_SECRET_ACCESS_KEY": "secret",
            "S3_ADDRESSING_STYLE": "path",
        }
    )

    assert storage is not None
    assert options["service"] == "s3"
    assert options["endpoint_url"] == "https://objects.example.test"
    assert options["region_name"] == "eu-central-1"
    assert options["aws_access_key_id"] == "access"
    assert options["aws_secret_access_key"] == "secret"
    assert storage._client is client


def test_s3_config_is_optional_but_rejects_partial_credentials() -> None:
    assert S3ObjectStorage.from_config({}) is None

    with pytest.raises(ValueError, match="must all be configured"):
        S3ObjectStorage.from_config({"S3_BUCKET": "materials"})


def test_s3_upload_read_and_delete_use_a_stable_pdf_object_key() -> None:
    client = FakeS3Client()
    storage = S3ObjectStorage(client, "materials")
    content = b"%PDF-1.7 test"

    storage.put_pdf(42, content)
    assert client.calls[0] == (
        "put_object",
        {
            "Bucket": "materials",
            "Key": "materials/42.pdf",
            "Body": content,
            "ContentType": "application/pdf",
        },
    )
    assert storage.get_pdf(42) == content
    storage.delete_pdf(42)
    assert client.pdf is None


def test_s3_read_reports_missing_objects_and_provider_errors() -> None:
    client = FakeS3Client()
    storage = S3ObjectStorage(client, "materials")

    with pytest.raises(StoredObjectNotFoundError):
        storage.get_pdf(42)

    client.get_error = ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")
    with pytest.raises(ObjectStorageError):
        storage.get_pdf(42)
