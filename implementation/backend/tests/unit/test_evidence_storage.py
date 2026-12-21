"""T090 — content-addressed storage: dedupe, atomic write, path safety."""

import hashlib

import pytest

from app.modules.evidence import storage


def test_write_read_and_dedupe():
    content = b"evidence bytes"
    digest = hashlib.sha256(content).hexdigest()
    key = storage.write(digest, content)
    assert key == f"sha256/{digest[:2]}/{digest[2:4]}/{digest}"
    assert storage.read(key) == content
    assert storage.write(digest, b"different!") == key  # stored once; never overwritten
    assert storage.read(key) == content


def test_path_traversal_rejected():
    with pytest.raises(ValueError):
        storage.read("../../outside")
