import os
import re
import stat
import zipfile
from pathlib import PurePosixPath
from werkzeug.utils import secure_filename

IGNORED_DIRS = {"__pycache__", ".git", "venv", ".venv", "node_modules"}
SUPPORTED_PYTHON_EXT = ".py"
SUPPORTED_MARKDOWN_EXT = ".md"
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB safety cap against zip bombs

UNSUPPORTED_SOURCE_EXTENSIONS: dict[str, str] = {
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".kt": "Kotlin",
    ".swift": "Swift",
}


class UploadValidationError(Exception):
    """Raised when an uploaded project archive fails validation or extraction."""


def get_stream_size(file_storage) -> int:
    """Return the byte size of an uploaded FileStorage stream without consuming it."""
    stream = file_storage.stream
    current_pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(current_pos, os.SEEK_SET)
    return size


def validate_zip_upload(file_storage, max_size_bytes: int) -> str:
    """Validate uploaded file presence, .zip extension, and file size."""
    if file_storage is None or not file_storage.filename:
        raise UploadValidationError("No file was provided. Please select a .zip archive.")

    filename = secure_filename(file_storage.filename)
    if not filename or not filename.lower().endswith(".zip"):
        raise UploadValidationError("Invalid file type. Only .zip project archives are supported.")

    file_size = get_stream_size(file_storage)
    if file_size <= 0:
        raise UploadValidationError("The uploaded ZIP file is empty.")
    if file_size > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise UploadValidationError(f"File exceeds the maximum allowed size of {max_mb} MB.")

    return filename


def is_symlink(zip_info: zipfile.ZipInfo) -> bool:
    """Check whether a ZipInfo entry represents a symbolic link."""
    mode = (zip_info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def validate_member_parts(member_name: str) -> tuple[str, ...] | None:
    """Validate and normalize a ZIP member path; return None for ignored folders."""
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise UploadValidationError(f"Unsafe absolute path detected in archive: {member_name}")

    pure_path = PurePosixPath(normalized)
    parts = [part for part in pure_path.parts if part not in ("", ".")]

    if not parts:
        return None

    if ".." in parts:
        raise UploadValidationError(f"Unsafe path traversal detected in archive: {member_name}")

    if any(part in IGNORED_DIRS for part in parts[:-1]):
        return None

    return tuple(parts)
