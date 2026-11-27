"""T101 — evidence validation: magic-byte types, limits, whole-submission rejection."""

import pytest

from app.core.errors import PayloadTooLarge, ValidationFailed
from app.modules.evidence.validation import (
    UploadedFile,
    detect_media_type,
    sanitize_filename,
    validate_submission,
)
from tests.factories import EXE_BYTES, JPEG_BYTES, PDF_BYTES, PNG_BYTES, TEXT_BYTES


@pytest.mark.parametrize("content,media", [
    (PDF_BYTES, "application/pdf"), (PNG_BYTES, "image/png"), (JPEG_BYTES, "image/jpeg"),
    (TEXT_BYTES, "text/plain"),
])
def test_allowed_types_detected_from_content(content, media):
    _, files = validate_submission("ok", [UploadedFile("whatever.bin", content)])
    assert files[0].media_type == media and files[0].size_bytes == len(content)
    assert len(files[0].sha256) == 64


def test_disguised_executable_rejected():
    with pytest.raises(ValidationFailed) as exc:
        validate_submission("ok", [UploadedFile("invoice.pdf", EXE_BYTES)])
    assert exc.value.code == "FILE_TYPE_NOT_ALLOWED"


@pytest.mark.parametrize("content", [b"\xff\xfe\xfdnot utf8", b"text with \x00 nul"])
def test_invalid_text_rejected(content):
    assert detect_media_type(content) is None
    with pytest.raises(ValidationFailed):
        validate_submission("ok", [UploadedFile("a.txt", content)])


def test_oversize_file_is_413():
    big = PDF_BYTES + b" " * (10 * 1024 * 1024)
    with pytest.raises(PayloadTooLarge) as exc:
        validate_submission("ok", [UploadedFile("big.pdf", big)])
    assert exc.value.code == "FILE_TOO_LARGE" and exc.value.status == 413


def test_too_many_files():
    with pytest.raises(ValidationFailed) as exc:
        validate_submission("ok", [UploadedFile(f"{i}.txt", TEXT_BYTES) for i in range(6)])
    assert exc.value.code == "TOO_MANY_FILES"


def test_one_bad_file_rejects_whole_submission():
    with pytest.raises(ValidationFailed):
        validate_submission("ok", [UploadedFile("good.pdf", PDF_BYTES),
                                   UploadedFile("bad.exe", EXE_BYTES)])


@pytest.mark.parametrize("explanation", ["", "   ", "x" * 4001, None])
def test_explanation_required(explanation):
    with pytest.raises(ValidationFailed) as exc:
        validate_submission(explanation, [])
    assert exc.value.code == "INVALID_EXPLANATION"


def test_empty_file_rejected():
    with pytest.raises(ValidationFailed) as exc:
        validate_submission("ok", [UploadedFile("e.txt", b"")])
    assert exc.value.code == "EMPTY_FILE"


@pytest.mark.parametrize("raw,clean", [
    ("../../etc/passwd", "passwd"), ("C:\\Users\\x\\photo 1.png", "photo 1.png"),
    ("rép<o>rt?.pdf", "r_p_o_rt_.pdf"), ("", "file"), ("...", "file"),
])
def test_filename_sanitized(raw, clean):
    assert sanitize_filename(raw) == clean
