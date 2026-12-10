from flask import Blueprint, Response, current_app, jsonify, render_template
from werkzeug.utils import secure_filename

from backend.database.db import get_scan_history, get_scan_report
from backend.services.report_service import (
    format_scan_report_pdf,
    format_scan_report_text,
    save_report_file,
)

report_bp = Blueprint("report", __name__)


@report_bp.route("/reports")
@report_bp.route("/reports/<int:scan_id>")
def reports(scan_id: int | None = None):
    """Render the Reports page with a selected or most recent scan report."""
    db_path = current_app.config["DATABASE_PATH"]
    scans = get_scan_history(db_path, limit=25)
    selected_report = None

    if scan_id is not None:
        selected_report = get_scan_report(db_path, scan_id)
    elif scans:
        selected_report = get_scan_report(db_path, scans[0]["id"])

    return render_template(
        "reports.html",
        scans=scans,
        report=selected_report,
        active_page="reports",
        page_title="Reports",
        page_subtitle="Inspect consistency reports and export to PDF or TXT",
    )


@report_bp.route("/api/scans/<int:scan_id>", methods=["GET"])
def get_scan(scan_id: int):
    """Return a stored scan report and its detected issues by scan ID."""
    db_path = current_app.config["DATABASE_PATH"]
    report = get_scan_report(db_path, scan_id)
    if report is None:
        return jsonify({"error": f"Scan #{scan_id} was not found."}), 404
    return jsonify(report), 200


@report_bp.route("/api/scans/<int:scan_id>/download", methods=["GET"])
def download_scan_report(scan_id: int):
    """Download a stored scan report as a formatted .txt file and save in storage/reports."""
    db_path = current_app.config["DATABASE_PATH"]
    reports_dir = current_app.config["REPORTS_FOLDER"]
    report = get_scan_report(db_path, scan_id)
    if report is None:
        return jsonify({"error": f"Scan #{scan_id} was not found."}), 404

    report_text = format_scan_report_text(report)
    safe_project = secure_filename(report["scan"]["project_name"]) or "project"
    filename = f"drifttrace-report-{safe_project}-scan-{scan_id}.txt"
    save_report_file(reports_dir, filename, report_text)

    return Response(
        report_text,
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@report_bp.route("/api/scans/<int:scan_id>/download/pdf", methods=["GET"])
def download_scan_report_pdf(scan_id: int):
    """Download a stored scan report as a formatted PDF file and save in storage/reports."""
    db_path = current_app.config["DATABASE_PATH"]
    reports_dir = current_app.config["REPORTS_FOLDER"]
    report = get_scan_report(db_path, scan_id)
    if report is None:
        return jsonify({"error": f"Scan #{scan_id} was not found."}), 404

    pdf_bytes = format_scan_report_pdf(report)
    safe_project = secure_filename(report["scan"]["project_name"]) or "project"
    filename = f"drifttrace-report-{safe_project}-scan-{scan_id}.pdf"
    save_report_file(reports_dir, filename, pdf_bytes)

    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
