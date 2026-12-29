"""Local file validation based on size, extension, MIME and content signature."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = frozenset({".pdf", ".docx", ".xlsx", ".txt"})
MIME_TYPES = {
    ".pdf": frozenset({"application/pdf"}),
    ".docx": frozenset({
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    }),
    ".xlsx": frozenset({
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    }),
    ".txt": frozenset({"text/plain"}),
}


class FileSecurityError(ValueError):
    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class FileSecurityResult:
    filename: str
    extension: str
    file_type: str
    mime_type: str
    size: int
    file_hash: str


def calculate_file_hash(data: bytes) -> str:
    if not isinstance(data, bytes):
        raise FileSecurityError("File content must be bytes.")
    return hashlib.sha256(data).hexdigest()


def _validate_signature(extension: str, data: bytes) -> None:
    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise FileSecurityError("File content does not match PDF format.", status_code=415)
        return
    if extension == ".txt":
        if b"\x00" in data:
            raise FileSecurityError("Text file contains binary content.", status_code=415)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FileSecurityError("Text file must be UTF-8 encoded.", status_code=415) from exc
        return
    try:
        with ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (BadZipFile, OSError) as exc:
        raise FileSecurityError("Office file is not a valid ZIP package.", status_code=415) from exc
    required_prefix = "word/" if extension == ".docx" else "xl/"
    if "[Content_Types].xml" not in names or not any(
        name.startswith(required_prefix) for name in names
    ):
        raise FileSecurityError(
            f"File content does not match {extension[1:].upper()} format.",
            status_code=415,
        )


def inspect_file(
    filename: str,
    data: bytes,
    declared_mime: str | None = None,
    *,
    max_size: int = MAX_FILE_SIZE,
    allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS,
) -> FileSecurityResult:
    safe_name = Path(filename or "").name
    extension = Path(safe_name).suffix.lower()
    if not safe_name or extension not in allowed_extensions:
        raise FileSecurityError(
            "Supported file types: PDF, DOCX, XLSX, TXT.", status_code=415
        )
    if max_size <= 0:
        raise FileSecurityError("File size limit must be positive.")
    if not isinstance(data, bytes) or not data:
        raise FileSecurityError("File is empty.")
    if len(data) > max_size:
        raise FileSecurityError(
            f"File exceeds the {max_size // (1024 * 1024)} MB limit.",
            status_code=413,
        )
    normalized_mime = (declared_mime or "").split(";", 1)[0].strip().lower()
    expected = MIME_TYPES[extension]
    if normalized_mime and normalized_mime not in expected:
        raise FileSecurityError(
            "Declared MIME type does not match the file extension.", status_code=415
        )
    _validate_signature(extension, data)
    mime_type = normalized_mime or next(iter(expected))
    return FileSecurityResult(
        filename=safe_name,
        extension=extension,
        file_type=extension[1:].upper(),
        mime_type=mime_type,
        size=len(data),
        file_hash=calculate_file_hash(data),
    )
