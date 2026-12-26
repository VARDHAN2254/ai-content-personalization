"""Provider-agnostic private ObjectStorageAdapter (DEC-04 pending; local dev/CI adapter)."""

import os
import tempfile
from pathlib import Path
from typing import Protocol


class ObjectStorageAdapter(Protocol):
    """Narrow S3-compatible contract isolating cloud SDKs from document business logic."""

    def put_bytes(self, *, key: str, data: bytes, content_type: str) -> None: ...

    def get_bytes(self, *, key: str) -> bytes: ...

    def delete_object(self, *, key: str) -> bool: ...

    def exists(self, *, key: str) -> bool: ...


class LocalObjectStorageAdapter:
    """Local filesystem adapter for development and offline CI with path-traversal protection."""

    def __init__(self, root_dir: str | Path | None = None) -> None:
        base = (
            Path(root_dir)
            if root_dir
            else Path(tempfile.gettempdir()) / "acp_private_object_storage"
        )
        self._root = base.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        if not key or "\x00" in key or key.startswith(("/", "\\")):
            raise ValueError("Invalid object storage key.")
        candidate = (self._root / key).resolve()
        try:
            candidate.relative_to(self._root)
        except ValueError as exc:
            raise ValueError("Object storage key escaped storage root.") from exc
        return candidate

    def put_bytes(self, *, key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        dest = self._safe_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest.with_suffix(dest.suffix + ".tmp")
        try:
            tmp_path.write_bytes(data)
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            tmp_path.replace(dest)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def get_bytes(self, *, key: str) -> bytes:
        path = self._safe_path(key)
        if not path.is_file():
            raise FileNotFoundError("Stored document object not found.")
        return path.read_bytes()

    def delete_object(self, *, key: str) -> bool:
        path = self._safe_path(key)
        if path.is_file():
            path.unlink(missing_ok=True)
            return True
        return False

    def exists(self, *, key: str) -> bool:
        return self._safe_path(key).is_file()
