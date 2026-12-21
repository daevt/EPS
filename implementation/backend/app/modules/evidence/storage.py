"""Content-addressed evidence storage (T090; research.md R10).

Key: ``sha256/ab/cd/<hash>``. Files are written to a temp file then atomically renamed, and
identical content is stored once. Stored files are never modified. A file written for a
command whose database transaction later rolls back is harmless (unreferenced content).
"""

import os
import tempfile
from pathlib import Path

from app.config import get_settings


def _root() -> Path:
    root = Path(get_settings().EVIDENCE_STORAGE_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root


def key_for(sha256: str) -> str:
    return f"sha256/{sha256[:2]}/{sha256[2:4]}/{sha256}"


def _path(key: str) -> Path:
    root = _root().resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise ValueError("invalid storage key")
    return path


def write(sha256: str, content: bytes) -> str:
    key = key_for(sha256)
    path = _path(key)
    if path.exists():
        return key  # dedupe: identical content already stored
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
        os.replace(tmp, path)  # atomic on the same filesystem
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return key


def read(key: str) -> bytes:
    return _path(key).read_bytes()


def exists(key: str) -> bool:
    return _path(key).exists()
