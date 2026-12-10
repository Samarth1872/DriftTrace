"""
File handling utilities for DriftTrace.
Handles ZIP extraction, file discovery, and project processing.
"""

import os
import shutil
import uuid
import zipfile
from typing import Any

from backend.utils.validators import (
    IGNORED_DIRS,
    MAX_UNCOMPRESSED_BYTES,
    SUPPORTED_MARKDOWN_EXT,
    SUPPORTED_PYTHON_EXT,
    UNSUPPORTED_SOURCE_EXTENSIONS,
    UploadValidationError,
    is_symlink,
    validate_member_parts,
    validate_zip_upload,
)
from backend.analyzer.language_detector import (
    detect_language,
    get_all_supported_extensions,
    get_markdown_extensions,
    get_source_extensions,
    group_files_by_language,
    is_markdown_file,
    is_supported_source_file,
)


def safe_extract_zip(zip_path: str, extract_dir: str) -> None:
    """Safely extract a ZIP archive into extract_dir, blocking traversal and symlinks."""
    os.makedirs(extract_dir, exist_ok=True)
    real_extract_dir = os.path.realpath(extract_dir)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            total_uncompressed = 0

            for info in zf.infolist():
                if info.is_dir():
                    continue

                if is_symlink(info):
                    raise UploadValidationError(
                        f"Symbolic links are not allowed in uploaded archives: {info.filename}"
                    )

                total_uncompressed += info.file_size
                if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                    raise UploadValidationError(
                        "Archive uncompressed size exceeds the 50 MB safety limit."
                    )

                parts = validate_member_parts(info.filename)
                if parts is None:
                    continue

                target_path = os.path.realpath(os.path.join(real_extract_dir, *parts))
                if os.path.commonpath([real_extract_dir, target_path]) != real_extract_dir:
                    raise UploadValidationError(
                        f"Unsafe extraction path detected: {info.filename}"
                    )

                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("The uploaded file is not a valid or readable ZIP archive.") from exc


def discover_project_files(project_dir: str) -> dict[str, Any]:
    """
    Walk project_dir and classify all supported files by language.

    Returns:
        Dictionary with:
        - files_by_language: dict mapping language -> list of relative file paths
        - unsupported_files: list of unsupported file paths
        - unsupported_by_language: dict mapping language name -> count
    """
    files_by_language: dict[str, list[str]] = {}
    unsupported_files: list[str] = []
    unsupported_by_language: dict[str, int] = {}

    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]

        for fname in files:
            _, ext = os.path.splitext(fname.lower())
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, project_dir).replace("\\", "/")

            language = detect_language(full_path)
            if language:
                if language == "Markdown":
                    # Markdown files go to a special key
                    files_by_language.setdefault("Markdown", []).append(rel_path)
                else:
                    files_by_language.setdefault(language, []).append(rel_path)
            elif ext in UNSUPPORTED_SOURCE_EXTENSIONS:
                lang = UNSUPPORTED_SOURCE_EXTENSIONS[ext]
                unsupported_files.append(rel_path)
                unsupported_by_language[lang] = unsupported_by_language.get(lang, 0) + 1

    # Sort all file lists
    for lang in files_by_language:
        files_by_language[lang].sort()
    unsupported_files.sort()

    return {
        "files_by_language": files_by_language,
        "unsupported_files": unsupported_files,
        "unsupported_by_language": dict(sorted(unsupported_by_language.items())),
    }


def discover_supported_files(project_dir: str) -> tuple[list[str], list[str]]:
    """Walk project_dir and return sorted relative paths for .py and .md files (legacy)."""
    discovered = discover_project_files(project_dir)
    python_files = discovered["files_by_language"].get("Python", [])
    markdown_files = discovered["files_by_language"].get("Markdown", [])
    return python_files, markdown_files


def build_compatibility_warning(
    markdown_count: int,
    unsupported_count: int,
    unsupported_by_language: dict[str, int],
    files_by_language: dict[str, list[str]] | None = None,
) -> str | None:
    """Build a clear user-facing warning for unsupported files or missing docs."""
    warnings: list[str] = []

    if unsupported_count > 0:
        lang_summary = ", ".join(
            f"{lang}: {cnt}" for lang, cnt in unsupported_by_language.items()
        )
        warnings.append(
            f"{unsupported_count} unsupported source file(s) detected ({lang_summary}). "
            "Unsupported languages are not analyzed."
        )

    if markdown_count == 0:
        warnings.append(
            "No Markdown (.md) documentation files were found. "
            "Scanning will continue and report missing documentation."
        )

    # Warn about languages with files but no analyzer
    if files_by_language:
        from backend.analyzer import is_analyzer_available
        for lang, files in files_by_language.items():
            if lang != "Markdown" and files and not is_analyzer_available(lang):
                warnings.append(
                    f"{len(files)} {lang} file(s) found but analyzer not available. "
                    f"Install required dependencies for {lang} support."
                )

    return " ".join(warnings) if warnings else None


def process_project_upload(
    file_storage,
    upload_root: str,
    extracted_root: str,
    max_size_bytes: int,
) -> dict[str, Any]:
    """Validate ZIP in upload_root, safely extract into extracted_root, and inspect files."""
    sanitized_filename = validate_zip_upload(file_storage, max_size_bytes)
    project_name = os.path.splitext(sanitized_filename)[0] or "project"

    unique_id = uuid.uuid4().hex[:8]
    project_folder = f"{project_name}_{unique_id}"
    project_root = os.path.join(extracted_root, project_folder)
    extract_dir = os.path.join(project_root, "source")
    os.makedirs(upload_root, exist_ok=True)
    temp_zip_path = os.path.join(upload_root, f"{project_folder}_{sanitized_filename}")

    os.makedirs(project_root, exist_ok=True)

    try:
        file_storage.save(temp_zip_path)
        safe_extract_zip(temp_zip_path, extract_dir)
        discovered = discover_project_files(extract_dir)

        files_by_language = discovered["files_by_language"]
        python_files = files_by_language.get("Python", [])
        markdown_files = files_by_language.get("Markdown", [])
        unsupported_files = discovered["unsupported_files"]
        unsupported_by_language = discovered["unsupported_by_language"]

        # Check if we have any analyzable source files
        has_analyzable_files = False
        from backend.analyzer import is_analyzer_available
        for lang, files in files_by_language.items():
            if lang != "Markdown" and files and is_analyzer_available(lang):
                has_analyzable_files = True
                break

        if not has_analyzable_files:
            if unsupported_files:
                lang_summary = ", ".join(
                    f"{lang} ({cnt})" for lang, cnt in unsupported_by_language.items()
                )
                raise UploadValidationError(
                    f"No analyzable source files were found. "
                    f"Detected unsupported source files: {lang_summary}. "
                    "Supported languages: Python, Java, C, C++, JavaScript."
                )
            if markdown_files:
                raise UploadValidationError(
                    "No analyzable source files were found to analyze against the Markdown documentation."
                )
            raise UploadValidationError(
                "No supported source or Markdown (.md) files were found in the project."
            )

        warning = build_compatibility_warning(
            len(markdown_files),
            len(unsupported_files),
            unsupported_by_language,
            files_by_language,
        )

        # Build supported analysis string
        supported_langs = [
            lang for lang, files in files_by_language.items()
            if lang != "Markdown" and files and is_analyzer_available(lang)
        ]
        supported_analysis = " + ".join(supported_langs + (["Markdown"] if markdown_files else []))

        return {
            "project_name": project_name,
            "project_id": project_folder,
            "files_by_language": {lang: len(files) for lang, files in files_by_language.items()},
            "python_files_count": len(python_files),
            "markdown_files_count": len(markdown_files),
            "unsupported_files_count": len(unsupported_files),
            "unsupported_by_language": unsupported_by_language,
            "unsupported_files": unsupported_files,
            "supported_analysis": supported_analysis,
            "warning": warning,
            "files_by_language": files_by_language,
        }
    except Exception:
        shutil.rmtree(project_root, ignore_errors=True)
        raise
    finally:
        if os.path.exists(temp_zip_path):
            os.remove(temp_zip_path)


def cleanup_project_folder(extracted_root: str, project_folder: str) -> bool:
    """Safely remove an extracted project directory inside extracted_root."""
    if not project_folder or project_folder in (".", ".."):
        return False

    real_root = os.path.realpath(extracted_root)
    real_target = os.path.realpath(os.path.join(real_root, project_folder))

    if real_target == real_root or os.path.commonpath([real_root, real_target]) != real_root:
        return False

    if os.path.isdir(real_target):
        shutil.rmtree(real_target, ignore_errors=True)
        return True
    return False