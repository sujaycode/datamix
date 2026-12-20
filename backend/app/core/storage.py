import os
import tempfile
from pathlib import Path
from typing import Protocol


class AttachmentStorage(Protocol):
    def write_bytes(self, storage_key: str, data: bytes) -> None: ...
    def read_bytes(self, storage_key: str) -> bytes: ...
    def delete(self, storage_key: str) -> None: ...


class LocalDiskStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, storage_key: str) -> Path:
        key_path = Path(storage_key)
        if key_path.is_absolute() or ".." in key_path.parts or not key_path.parts:
            raise ValueError("Invalid storage key")
        resolved = (self._root / key_path).resolve()
        if not resolved.is_relative_to(self._root):
            raise ValueError("Storage key escapes root directory")
        return resolved

    def write_bytes(self, storage_key: str, data: bytes) -> None:
        target = self._resolve_key(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_key(storage_key)
        return target.read_bytes()

    def delete(self, storage_key: str) -> None:
        target = self._resolve_key(storage_key)
        try:
            target.unlink()
        except FileNotFoundError:
            return
