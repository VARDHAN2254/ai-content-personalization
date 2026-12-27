"""Opt-in S3-compatible private ObjectStorageAdapter (DEC-04 staging: Neon Object Storage / B2)."""

from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

_NOT_FOUND_CODES = frozenset({"NoSuchKey", "404", "NotFound"})


def build_s3_client_config() -> Config:
    """Enforce path-style addressing and SigV4 required by Neon Object Storage."""
    return Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
    )


def _validate_object_key(key: str) -> str:
    if not key or "\x00" in key or key.startswith(("/", "\\")):
        raise ValueError("Invalid object storage key.")
    parts = key.replace("\\", "/").split("/")
    if any(part == ".." for part in parts):
        raise ValueError("Object storage key must not contain parent-directory traversal.")
    return key


def _is_not_found_error(exc: ClientError) -> bool:
    code = str(exc.response.get("Error", {}).get("Code", ""))
    return code in _NOT_FOUND_CODES


class S3ObjectStorageAdapter:
    """Private S3-compatible adapter enforcing path-style addressing and SigV4."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str,
        region: str,
        access_key_id: str,
        secret_access_key: str,
        client: Any = None,
    ) -> None:
        cleaned_bucket = bucket.strip()
        if not cleaned_bucket:
            raise ValueError("S3_BUCKET must be non-empty.")

        if client is None:
            missing = [
                name
                for name, value in (
                    ("AWS_ENDPOINT_URL_S3", endpoint_url),
                    ("AWS_REGION", region),
                    ("AWS_ACCESS_KEY_ID", access_key_id),
                    ("AWS_SECRET_ACCESS_KEY", secret_access_key),
                )
                if not value.strip()
            ]
            if missing:
                raise ValueError("Missing required S3 configuration: " + ", ".join(missing))
            self._config = build_s3_client_config()
            self._client: Any = boto3.client(
                "s3",
                endpoint_url=endpoint_url.strip(),
                region_name=region.strip(),
                aws_access_key_id=access_key_id.strip(),
                aws_secret_access_key=secret_access_key.strip(),
                config=self._config,
            )
        else:
            self._config = build_s3_client_config()
            self._client = client

        self._bucket = cleaned_bucket

    @property
    def client_config(self) -> Config:
        return self._config

    def put_bytes(self, *, key: str, data: bytes, content_type: str) -> None:
        safe_key = _validate_object_key(key)
        # Never set public ACLs; bucket must remain strictly private.
        self._client.put_object(
            Bucket=self._bucket,
            Key=safe_key,
            Body=data,
            ContentType=content_type,
        )

    def get_bytes(self, *, key: str) -> bytes:
        safe_key = _validate_object_key(key)
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=safe_key)
        except ClientError as exc:
            if _is_not_found_error(exc):
                raise FileNotFoundError("Stored document object not found.") from exc
            raise RuntimeError("Failed to read object from private storage.") from exc
        body = response["Body"]
        raw: bytes = body.read()
        return raw

    def delete_object(self, *, key: str) -> bool:
        safe_key = _validate_object_key(key)
        if not self.exists(key=safe_key):
            return False
        try:
            self._client.delete_object(Bucket=self._bucket, Key=safe_key)
        except ClientError as exc:
            if _is_not_found_error(exc):
                return False
            raise RuntimeError("Failed to delete object from private storage.") from exc
        return True

    def exists(self, *, key: str) -> bool:
        safe_key = _validate_object_key(key)
        try:
            self._client.head_object(Bucket=self._bucket, Key=safe_key)
        except ClientError as exc:
            if _is_not_found_error(exc):
                return False
            raise RuntimeError("Failed to inspect object in private storage.") from exc
        return True
