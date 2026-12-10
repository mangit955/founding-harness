"""Blob storage for artifacts: uploaded knowledge files, frozen Version exports, eval reports.

`BlobStore` is the seam; `LocalBlobStore` writes to a directory (a Docker volume in compose).
An S3-compatible store would implement the same two methods.
"""

import re
from pathlib import Path
from typing import Protocol

_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*(/[a-zA-Z0-9][a-zA-Z0-9._-]*)*$")


class BlobStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...


class InvalidBlobKey(ValueError):
    pass


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        # Keys are plain relative paths; anything else (.., absolute paths) is rejected
        # so a key can never escape the storage root.
        if not _KEY_PATTERN.fullmatch(key) or ".." in key.split("/"):
            raise InvalidBlobKey(key)
        return self._root / key

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # atomic rename: readers never see a half-written file

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()
