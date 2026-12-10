import os
from flask import Blueprint, current_app, jsonify, render_template, request

from backend.database.db import get_scan_history, get_scan_report
from backend.services.scan_service import run_and_save_analysis
from backend.utils.file_handler import discover_project_files

scan_bp = Blueprint("scan", __name__)


@scan_bp.route("/new-scan")
def new_scan():
    """Render the New Scan upload and compatibility check page."""
    return render_template(
        "new_scan.html",
        active_page="new-scan",
        page_title="New Scan",
        page_subtitle="Upload a project ZIP archive and inspect compatibility before analysis",
    )


@scan_bp.route("/scan-results")
@scan_bp.route("/scan-results/<int:scan_id>")
def scan_results(scan_id: int | None = None):
    """Render detailed scan results for a given scan or the most recent scan."""
    db_path = current_app.config["DATABASE_PATH"]
    report = None
    if scan_id is not None:
        report = get_scan_report(db_path, scan_id)
    else:
        history = get_scan_history(db_path, limit=1)
        if history:
            report = get_scan_report(db_path, history[0]["id"])

    return render_template(
        "scan_results.html",
        report=report,
        active_page="scan-results",
        page_title="Scan Results",
        page_subtitle="Detailed consistency analysis findings and evidence",
    )


@scan_bp.route("/api/analyze", methods=["POST"])
def analyze_inspected_project():
    """Run consistency analysis on an already-inspected project directory."""
    payload = request.get_json(silent=True) or {}
    project_id = str(payload.get("project_id") or "").strip()
    project_name = str(payload.get("project_name") or "").strip() or "project"

    if not project_id or "/" in project_id or "\\" in project_id or project_id in (".", ".."):
        return jsonify({"error": "Invalid project identifier."}), 400

    extracted_root = current_app.config["EXTRACTED_FOLDER"]
    real_root = os.path.realpath(extracted_root)
    extract_dir = os.path.realpath(os.path.join(real_root, project_id, "source"))

    if os.path.commonpath([real_root, extract_dir]) != real_root or not os.path.isdir(extract_dir):
        return jsonify({"error": "Extracted project files could not be found. Please re-upload the ZIP."}), 404

    discovered = discover_project_files(extract_dir)
    files_by_language = discovered["files_by_language"]

    # Check if we have any analyzable files
    has_analyzable = False
    from backend.analyzer import is_analyzer_available
    for lang, files in files_by_language.items():
        if lang != "Markdown" and files and is_analyzer_available(lang):
            has_analyzable = True
            break

    if not has_analyzable:
        return jsonify({"error": "No analyzable source files found for analysis."}), 400

    db_path = current_app.config["DATABASE_PATH"]
    scan_id, consistency_report = run_and_save_analysis(
        db_path,
        extract_dir,
        project_name=project_name,
        project_id=project_id,
        files_by_language=files_by_language,
    )

    return (
        jsonify(
            {
                "scan_id": scan_id,
                "project_name": project_name,
                "project_id": project_id,
                "files_by_language": {lang: len(files) for lang, files in files_by_language.items()},
                "python_files_count": len(files_by_language.get("Python", [])),
                "markdown_files_count": len(files_by_language.get("Markdown", [])),
                "unsupported_files_count": len(discovered["unsupported_files"]),
                "unsupported_by_language": discovered["unsupported_by_language"],
                "supported_analysis": " + ".join([
                    lang for lang, files in files_by_language.items()
                    if lang != "Markdown" and files and is_analyzer_available(lang)
                ] + (["Markdown"] if files_by_language.get("Markdown") else [])),
                "summary": consistency_report["summary"],
                "issues": consistency_report["issues"],
            }
        ),
        200,
    )