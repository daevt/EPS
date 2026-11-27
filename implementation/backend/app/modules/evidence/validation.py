"""Whole-submission evidence validation (T089; spec FR-086, FR-087, AS-9, AS-15).

Everything is validated BEFORE anything is stored; one bad file rejects the whole
submission (no partial receipt). File types are detected from content (magic bytes), never
from the file name, so a renamed executable is rejected.
"""

import hashlib
import os
import re
from dataclasses import dataclass

import filetype

from app.config import get_settings
from app.core.errors import PayloadTooLarge, ValidationFailed

MAX_EXPLANATION = 4000
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")


@dataclass(frozen=True)
class UploadedFile:
    filename: str
    content: bytes


@dataclass(frozen=True)
class ValidatedFile:
    original_filename: str
    media_type: str
    size_bytes: int
    sha256: str
    content: bytes


def sanitize_filename(name: str | None) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))
    cleaned = _SAFE_NAME.sub("_", base).strip(" .")
    return (cleaned or "file")[:200]


def detect_media_type(content: bytes) -> str | None:
    kind = filetype.guess(content)
    if kind is not None:
        return kind.mime
    if b"\x00" in content:
        return None
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "text/plain"


def validate_explanation(explanation: str | None, field: str = "explanation") -> str:
    cleaned = (explanation or "").strip()
    if not cleaned or len(cleaned) > MAX_EXPLANATION:
        raise ValidationFailed(f"{field} must be 1-{MAX_EXPLANATION} characters",
                               code="INVALID_EXPLANATION",
                               errors=[{"field": field, "message": "1-4000 characters"}])
    return cleaned


def validate_files(files: list[UploadedFile]) -> list[ValidatedFile]:
    settings = get_settings()
    if len(files) > settings.EVIDENCE_MAX_FILES:
        raise ValidationFailed(f"At most {settings.EVIDENCE_MAX_FILES} files are allowed",
                               code="TOO_MANY_FILES")
    allowed = set(settings.evidence_allowed_types)
    result: list[ValidatedFile] = []
    for f in files:
        name = sanitize_filename(f.filename)
        if not f.content:
            raise ValidationFailed(f"File {name!r} is empty", code="EMPTY_FILE")
        if len(f.content) > settings.evidence_max_file_bytes:
            raise PayloadTooLarge(
                f"File {name!r} exceeds {settings.EVIDENCE_MAX_FILE_MB} MB",
                code="FILE_TOO_LARGE")
        media_type = detect_media_type(f.content)
        if media_type not in allowed:
            raise ValidationFailed(
                f"File {name!r} is not an allowed type (PDF, PNG, JPEG, plain text)",
                code="FILE_TYPE_NOT_ALLOWED")
        result.append(ValidatedFile(name, media_type, len(f.content),
                                    hashlib.sha256(f.content).hexdigest(), f.content))
    return result


def validate_submission(explanation: str | None,
                        files: list[UploadedFile]) -> tuple[str, list[ValidatedFile]]:
    return validate_explanation(explanation), validate_files(files)
