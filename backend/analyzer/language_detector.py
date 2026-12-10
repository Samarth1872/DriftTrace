"""
Language detection based on file extensions.
"""

from typing import Any

# Mapping of file extensions to language names
EXTENSION_TO_LANGUAGE: dict[str, str] = {
    # Python
    ".py": "Python",
    # Java
    ".java": "Java",
    # C
    ".c": "C",
    ".h": "C",
    # C++
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".hh": "C++",
    ".hxx": "C++",
    # JavaScript
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    # Markdown (documentation)
    ".md": "Markdown",
    ".markdown": "Markdown",
}

# Language to supported extensions mapping
LANGUAGE_EXTENSIONS: dict[str, list[str]] = {
    "Python": [".py"],
    "Java": [".java"],
    "C": [".c", ".h"],
    "C++": [".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"],
    "JavaScript": [".js", ".jsx", ".mjs", ".cjs"],
    "Markdown": [".md", ".markdown"],
}

# Analyzer module names for dynamic loading
LANGUAGE_ANALYZER_MODULES: dict[str, str] = {
    "Python": "backend.analyzer.python_analyzer",
    "Java": "backend.analyzer.java_analyzer",
    "C": "backend.analyzer.c_analyzer",
    "C++": "backend.analyzer.cpp_analyzer",
    "JavaScript": "backend.analyzer.javascript_analyzer",
    "Markdown": "backend.analyzer.markdown_analyzer",
}


def detect_language(file_path: str) -> str | None:
    """
    Detect the programming language of a file based on its extension.

    Args:
        file_path: Path to the file

    Returns:
        Language name (e.g., "Python", "Java") or None if unknown
    """
    import os
    _, ext = os.path.splitext(file_path.lower())
    return EXTENSION_TO_LANGUAGE.get(ext)


def get_language_extensions(language: str) -> list[str]:
    """Get the list of file extensions for a given language."""
    return LANGUAGE_EXTENSIONS.get(language, [])


def get_supported_languages() -> list[str]:
    """Get list of all supported programming languages (excluding Markdown)."""
    return ["Python", "Java", "C", "C++", "JavaScript"]


def get_all_supported_extensions() -> list[str]:
    """Get all supported file extensions including Markdown."""
    return list(EXTENSION_TO_LANGUAGE.keys())


def get_source_extensions() -> list[str]:
    """Get all supported source code extensions (excluding Markdown)."""
    exts = []
    for lang in get_supported_languages():
        exts.extend(LANGUAGE_EXTENSIONS.get(lang, []))
    return exts


def get_markdown_extensions() -> list[str]:
    """Get Markdown file extensions."""
    return LANGUAGE_EXTENSIONS.get("Markdown", [])


def group_files_by_language(file_paths: list[str]) -> dict[str, list[str]]:
    """
    Group a list of file paths by their detected language.

    Args:
        file_paths: List of file paths

    Returns:
        Dictionary mapping language names to lists of file paths
    """
    grouped: dict[str, list[str]] = {}
    for path in file_paths:
        lang = detect_language(path)
        if lang:
            grouped.setdefault(lang, []).append(path)
    return grouped


def is_supported_source_file(file_path: str) -> bool:
    """Check if a file is a supported source code file (not Markdown)."""
    lang = detect_language(file_path)
    return lang in get_supported_languages()


def is_markdown_file(file_path: str) -> bool:
    """Check if a file is a Markdown documentation file."""
    lang = detect_language(file_path)
    return lang == "Markdown"


def get_analyzer_module(language: str) -> str | None:
    """Get the analyzer module path for a language."""
    return LANGUAGE_ANALYZER_MODULES.get(language)


def get_language_info() -> dict[str, Any]:
    """Get complete language support information for the frontend."""
    return {
        "supported_languages": get_supported_languages(),
        "language_extensions": LANGUAGE_EXTENSIONS,
        "all_extensions": get_all_supported_extensions(),
        "source_extensions": get_source_extensions(),
        "markdown_extensions": get_markdown_extensions(),
    }