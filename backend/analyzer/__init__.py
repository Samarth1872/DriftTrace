"""
Analyzer package with multi-language support.
"""

import importlib
import logging
from typing import Any

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
    ProjectAnalysisResult,
)
from backend.analyzer.language_detector import (
    detect_language,
    get_all_supported_extensions,
    get_language_extensions,
    get_language_info,
    get_markdown_extensions,
    get_supported_languages,
    get_source_extensions,
    group_files_by_language,
    is_markdown_file,
    is_supported_source_file,
)

logger = logging.getLogger(__name__)

# Analyzer module mapping
_ANALYZER_MODULES = {
    "Python": "backend.analyzer.python_analyzer",
    "Java": "backend.analyzer.java_analyzer",
    "C": "backend.analyzer.c_analyzer",
    "C++": "backend.analyzer.cpp_analyzer",
    "JavaScript": "backend.analyzer.javascript_analyzer",
    "Markdown": "backend.analyzer.markdown_analyzer",
}

_analyzer_cache: dict[str, BaseAnalyzer] = {}
_availability_cache: dict[str, bool] = {}


def get_analyzer(language: str) -> BaseAnalyzer | None:
    """
    Get or create an analyzer instance for the given language.

    Args:
        language: Language name (e.g., "Python", "Java")

    Returns:
        Analyzer instance or None if language not supported or unavailable
    """
    if language in _analyzer_cache:
        return _analyzer_cache[language]

    module_path = _ANALYZER_MODULES.get(language)
    if not module_path:
        logger.warning(f"No analyzer module for language: {language}")
        return None

    try:
        module = importlib.import_module(module_path)
        # Try to use create_analyzer factory function first
        if hasattr(module, "create_analyzer"):
            analyzer = module.create_analyzer()
        elif hasattr(module, f"{language}Analyzer"):
            analyzer_class = getattr(module, f"{language}Analyzer")
            analyzer = analyzer_class()
        else:
            logger.error(f"No analyzer class or factory in {module_path}")
            return None

        _analyzer_cache[language] = analyzer
        _availability_cache[language] = True
        return analyzer
    except Exception as exc:
        logger.warning(f"Failed to load analyzer for {language}: {exc}")
        _availability_cache[language] = False
        return None


def is_analyzer_available(language: str) -> bool:
    """Check if an analyzer is available for the given language."""
    if language in _availability_cache:
        return _availability_cache[language]

    analyzer = get_analyzer(language)
    return analyzer is not None


def get_available_languages() -> list[str]:
    """Get list of languages with available analyzers."""
    available = []
    for lang in get_supported_languages() + ["Markdown"]:
        if is_analyzer_available(lang):
            available.append(lang)
    return available


def analyze_file(file_path: str, base_dir: str | None = None, language: str | None = None) -> AnalysisResult | None:
    """
    Analyze a single file using the appropriate analyzer.

    Args:
        file_path: Path to the file
        base_dir: Base directory for relative paths
        language: Optional explicit language (auto-detected if not provided)

    Returns:
        AnalysisResult or None if unsupported
    """
    if language is None:
        language = detect_language(file_path)

    if language is None:
        return None

    analyzer = get_analyzer(language)
    if analyzer is None:
        return AnalysisResult(
            file=file_path,
            status="unsupported",
            error={"message": f"No analyzer available for {language}"},
            language=language,
        )

    return analyzer.analyze_file(file_path, base_dir)


def analyze_project_multi_language(
    project_dir: str,
    file_groups: dict[str, list[str]] | None = None,
) -> dict[str, ProjectAnalysisResult]:
    """
    Analyze a project with multiple languages.

    Args:
        project_dir: Root directory of the project
        file_groups: Optional pre-grouped files by language. If None, auto-discover.

    Returns:
        Dictionary mapping language names to ProjectAnalysisResult
    """
    if file_groups is None:
        # Discover all files
        import os
        all_files: list[str] = []
        for root, dirs, files in os.walk(project_dir):
            dirs[:] = [d for d in dirs if d not in {"__pycache__", ".git", "venv", ".venv", "node_modules"}]
            for fname in files:
                full_path = os.path.join(root, fname)
                rel_path = os.path.relpath(full_path, project_dir).replace("\\", "/")
                all_files.append(rel_path)

        file_groups = group_files_by_language(all_files)

    results: dict[str, ProjectAnalysisResult] = {}

    for language, files in file_groups.items():
        if language == "Markdown":
            # Markdown is handled separately
            continue

        analyzer = get_analyzer(language)
        if analyzer is None:
            logger.warning(f"Skipping {language} - analyzer not available")
            results[language] = ProjectAnalysisResult(
                language=language,
                summary={
                    "files_scanned": len(files),
                    "files_with_errors": len(files),
                    "total_functions": 0,
                    "total_classes": 0,
                    "total_methods": 0,
                },
                files=[
                    AnalysisResult(
                        file=f,
                        status="unsupported",
                        error={"message": f"Analyzer for {language} not available"},
                        language=language,
                    )
                    for f in files
                ],
            )
            continue

        results[language] = analyzer.analyze_project(project_dir, files)

    # Analyze Markdown separately
    if "Markdown" in file_groups:
        md_analyzer = get_analyzer("Markdown")
        if md_analyzer:
            results["Markdown"] = md_analyzer.analyze_project(project_dir, file_groups["Markdown"])

    return results


# Legacy exports for backward compatibility
from backend.analyzer.python_analyzer import (
    analyze_python_file,
    analyze_python_project,
    analyze_python_source,
)
from backend.analyzer.markdown_analyzer import (
    analyze_markdown_file,
    analyze_markdown_project,
    analyze_markdown_source,
)
from backend.analyzer.consistency_checker import run_consistency_checks

__all__ = [
    # Base classes
    "BaseAnalyzer",
    "AnalysisResult",
    "ProjectAnalysisResult",
    "FunctionInfo",
    "ClassInfo",
    "Parameter",
    # Language detection
    "detect_language",
    "get_supported_languages",
    "get_language_extensions",
    "get_source_extensions",
    "get_markdown_extensions",
    "get_all_supported_extensions",
    "get_language_info",
    "group_files_by_language",
    "is_supported_source_file",
    "is_markdown_file",
    # Factory
    "get_analyzer",
    "is_analyzer_available",
    "get_available_languages",
    "analyze_file",
    "analyze_project_multi_language",
    # Legacy
    "analyze_python_source",
    "analyze_python_file",
    "analyze_python_project",
    "analyze_markdown_source",
    "analyze_markdown_file",
    "analyze_markdown_project",
    "run_consistency_checks",
]