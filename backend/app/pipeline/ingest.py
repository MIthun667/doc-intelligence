"""File intake: identify type from content (never trust the extension), hash, and store safely."""
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}


class UnsupportedFileError(ValueError):
    pass


class CorruptFileError(ValueError):
    pass


@dataclass
class IngestedFile:
    file_type: str      # pdf | image | xlsx | xls | csv
    mime: str
    sha256: str
    size_bytes: int


def sniff_type(head: bytes, filename: str) -> tuple[str, str]:
    """Return (file_type, mime) from magic bytes. The extension only breaks the CSV/text tie."""
    if head.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "image", "image/tiff"
    if head.startswith(b"PK\x03\x04"):
        if Path(filename).suffix.lower() == ".xlsx":
            return "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        raise UnsupportedFileError("ZIP container that is not an .xlsx workbook")
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls", "application/vnd.ms-excel"
    if Path(filename).suffix.lower() == ".csv":
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head.decode("latin-1")
            except UnicodeDecodeError as e:  # pragma: no cover - latin-1 decodes anything
                raise CorruptFileError("CSV is not valid text") from e
        if b"\x00" in head:
            raise CorruptFileError("CSV contains binary data")
        return "csv", "text/csv"
    if Path(filename).suffix.lower() in ALLOWED_EXTENSIONS:
        raise CorruptFileError("File content does not match its extension (corrupted or mislabeled)")
    raise UnsupportedFileError(f"Unsupported file type: {filename}")


def inspect_bytes(data: bytes, filename: str) -> IngestedFile:
    if not data:
        raise CorruptFileError("Empty file")
    file_type, mime = sniff_type(data[:2048], filename)
    return IngestedFile(file_type, mime, hashlib.sha256(data).hexdigest(), len(data))


def store_bytes(data: bytes, storage_dir: Path, original_name: str) -> Path:
    """Store under a random name so user-supplied filenames never touch the filesystem path."""
    storage_dir.mkdir(parents=True, exist_ok=True)
    path = storage_dir / f"{uuid.uuid4().hex}{Path(original_name).suffix.lower()[:8]}"
    path.write_bytes(data)
    return path
