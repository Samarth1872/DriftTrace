from flask import Blueprint, current_app, jsonify, render_template

from backend.database.db import (
    clear_all_scans,
    delete_scan,
    get_dashboard_summary,
    get_scan_history,
)
from backend.utils.file_handler import cleanup_project_folder

history_bp = Blueprint("history", __name__)


@history_bp.route("/scan-history")
def scan_history():
    """Render the Scan History management page."""
    db_path = current_app.config["DATABASE_PATH"]
    scans = get_scan_history(db_path, limit=50)
    return render_template(
        "scan_history.html",
        scans=scans,
        active_page="scan-history",
        page_title="Scan History",
        page_subtitle="View, inspect, or delete previously saved project scans",
    )


@history_bp.route("/api/scans", methods=["GET"])
def list_scans():
    """Return dashboard summary metrics and scan history from SQLite."""
    db_path = current_app.config["DATABASE_PATH"]
    return jsonify(
        {
            "summary": get_dashboard_summary(db_path),
            "scans": get_scan_history(db_path, limit=50),
        }
    ), 200


@history_bp.route("/api/scans/<int:scan_id>", methods=["DELETE"])
def remove_scan(scan_id: int):
    """Delete a single scan record, its issues, and unused extracted files."""
    db_path = current_app.config["DATABASE_PATH"]
    extracted_root = current_app.config["EXTRACTED_FOLDER"]

    result = delete_scan(db_path, scan_id)
    if result is None:
        return jsonify({"error": f"Scan #{scan_id} was not found."}), 404

    if not result["folder_in_use"]:
        cleanup_project_folder(extracted_root, result["project_folder"])

    return jsonify(
        {
            "message": f"Scan #{scan_id} deleted successfully.",
            "deleted_scan_id": scan_id,
        }
    ), 200


@history_bp.route("/api/scans", methods=["DELETE"])
def remove_all_scans():
    """Clear all scan history, associated issues, and extracted project folders."""
    db_path = current_app.config["DATABASE_PATH"]
    extracted_root = current_app.config["EXTRACTED_FOLDER"]

    result = clear_all_scans(db_path)
    for folder in result["project_folders"]:
        cleanup_project_folder(extracted_root, folder)

    return jsonify(
        {
            "message": "All scan history cleared successfully.",
            "deleted_scans_count": result["deleted_scans_count"],
        }
    ), 200
