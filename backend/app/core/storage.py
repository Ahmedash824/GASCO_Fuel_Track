"""File storage abstraction for photo evidence.

Pilot: a local directory on a Docker volume (FUELTRACK_UPLOAD_DIR). The interface is
deliberately tiny so an S3-compatible store (e.g. MinIO on a GASCO server) can replace it
without touching callers. Files are never served from a public path: the API streams
them after an authorization check.
"""

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:  # keys are generated, but never trust a path
            raise ValueError("invalid storage key")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file then rename, so a crash never leaves a half-written photo.
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        """Only for temporary files (OCR pre-fill images). Evidence is never deleted."""
        self._path(key).unlink(missing_ok=True)


@lru_cache
def get_storage() -> Storage:
    """FastAPI dependency; tests override it with a temporary directory."""
    return LocalStorage(get_settings().upload_dir)
