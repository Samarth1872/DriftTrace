"""
Scan service for DriftTrace.
Orchestrates multi-language analysis and consistency checking.
"""

from typing import Any

from backend.analyzer import analyze_project_multi_language, get_analyzer
from backend.analyzer.consistency_checker import run_consistency_checks
from backend.analyzer.markdown_analyzer import MarkdownAnalyzer
from backend.database.db import save_scan_result


def run_and_save_analysis(
    db_path: str,
    extract_dir: str,
    *,
    project_name: str,
    project_id: str,
    files_by_language: dict[str, list[str]] | None = None,
) -> tuple[int, dict[str, Any]]:
    """
    Run multi-language analysis + Markdown + consistency checks and persist results to SQLite.

    Args:
        db_path: Path to SQLite database
        extract_dir: Extracted project source directory
        project_name: Project name
        project_id: Project folder ID
        files_by_language: Optional pre-discovered files grouped by language

    Returns:
        Tuple of (scan_id, consistency_report)
    """
    # Run multi-language code analysis
    code_reports = analyze_project_multi_language(extract_dir, files_by_language)

    # Run Markdown analysis separately
    markdown_files = files_by_language.get("Markdown", []) if files_by_language else None
    md_analyzer = MarkdownAnalyzer()
    markdown_report = md_analyzer.analyze_project(extract_dir, markdown_files)

    # Run consistency checks across all languages
    consistency_report = run_consistency_checks(code_reports, markdown_report)

    # Prepare summary for database
    total_python_files = 0
    total_markdown_files = len(markdown_files) if markdown_files else 0
    files_by_language_counts = {}
    language_details = {}

    for lang, report in code_reports.items():
        if lang == "Markdown":
            continue

        summary = report.summary if hasattr(report, "summary") else report.get("summary", {})
        files_scanned = summary.get("files_scanned", 0)
        files_by_language_counts[lang] = files_scanned
        total_python_files += files_scanned  # Keep for backward compat

        language_details[lang] = {
            "functions": summary.get("total_functions", 0),
            "classes": summary.get("total_classes", 0),
            "methods": summary.get("total_methods", 0),
            "errors": summary.get("files_with_errors", 0),
        }

    # Add Markdown to files_by_language_counts
    if markdown_files:
        files_by_language_counts["Markdown"] = len(markdown_files)

    # Save to database
    scan_id = save_scan_result(
        db_path,
        project_name=project_name,
        project_folder=project_id,
        python_files_count=total_python_files,
        markdown_files_count=total_markdown_files,
        consistency_report=consistency_report,
        files_by_language=files_by_language_counts,
        language_details=language_details,
    )

    return scan_id, consistency_report


def run_analysis_only(
    extract_dir: str,
    *,
    files_by_language: dict[str, list[str]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """
    Run analysis without saving to database.

    Returns:
        Tuple of (code_reports, markdown_report, consistency_report)
    """
    code_reports = analyze_project_multi_language(extract_dir, files_by_language)

    markdown_files = files_by_language.get("Markdown", []) if files_by_language else None
    md_analyzer = MarkdownAnalyzer()
    markdown_report = md_analyzer.analyze_project(extract_dir, markdown_files)

    consistency_report = run_consistency_checks(code_reports, markdown_report)

    return code_reports, markdown_report, consistency_report