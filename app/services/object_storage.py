"""S3-compatible object storage for material PDF files."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


class ObjectStorageNotConfiguredError(RuntimeError):
    """Raised when object storage is required but not configured."""


class ObjectStorageError(RuntimeError):
    """Raised when an object storage operation fails."""


class StoredObjectNotFoundError(LookupError):
    """Raised when the requested material object does not exist."""


class S3ObjectStorage:
    """Store material PDFs in an S3-compatible bucket."""

    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> S3ObjectStorage | None:
        """Create a client from Flask configuration, or return None if unset."""
        bucket = config.get("S3_BUCKET", "")
        access_key = config.get("S3_ACCESS_KEY_ID", "")
        secret_key = config.get("S3_SECRET_ACCESS_KEY", "")
        endpoint_url = config.get("S3_ENDPOINT_URL", "") or None

        if not any((bucket, access_key, secret_key, endpoint_url)):
            return None
        if not all((bucket, access_key, secret_key)):
            raise ValueError(
                "S3_BUCKET, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY "
                "must all be configured."
            )

        addressing_style = config.get("S3_ADDRESSING_STYLE", "path")
        if addressing_style not in {"auto", "path", "virtual"}:
            raise ValueError("S3_ADDRESSING_STYLE must be auto, path, or virtual.")

        client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=config.get("S3_REGION", "us-east-1"),
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(s3={"addressing_style": addressing_style}),
        )
        return cls(client, bucket)

    @staticmethod
    def _key(material_id: int) -> str:
        return f"materials/{material_id}.pdf"

    def put_pdf(self, material_id: int, content: bytes) -> None:
        """Upload PDF bytes under the material's stable object key."""
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=self._key(material_id),
                Body=content,
                ContentType="application/pdf",
            )
        except (BotoCoreError, ClientError) as exc:
            raise ObjectStorageError(
                "Unable to upload material to object storage."
            ) from exc

    def get_pdf(self, material_id: int) -> bytes:
        """Read a PDF object, raising a specific error when it is absent."""
        try:
            response = self._client.get_object(
                Bucket=self._bucket, Key=self._key(material_id)
            )
            body = response["Body"]
            try:
                return body.read()
            finally:
                body.close()
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in {"NoSuchKey", "NotFound", "404"}:
                raise StoredObjectNotFoundError(
                    f"Material file {material_id} was not found."
                ) from exc
            raise ObjectStorageError(
                "Unable to retrieve material from object storage."
            ) from exc
        except BotoCoreError as exc:
            raise ObjectStorageError(
                "Unable to retrieve material from object storage."
            ) from exc

    def delete_pdf(self, material_id: int) -> None:
        """Delete a material object."""
        try:
            self._client.delete_object(Bucket=self._bucket, Key=self._key(material_id))
        except (BotoCoreError, ClientError) as exc:
            raise ObjectStorageError(
                "Unable to delete material from object storage."
            ) from exc
