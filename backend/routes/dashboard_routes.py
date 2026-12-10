from flask import Blueprint, current_app, jsonify, render_template

from backend.database.db import get_dashboard_summary, get_scan_history

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def dashboard():
    """Render the main DriftTrace dashboard with real SQLite statistics."""
    db_path = current_app.config["DATABASE_PATH"]
    summary = get_dashboard_summary(db_path)
    scans = get_scan_history(db_path, limit=5)
    return render_template(
        "dashboard.html",
        summary=summary,
        scans=scans,
        active_page="dashboard",
        page_title="Dashboard",
        page_subtitle="Python AST & Markdown documentation consistency overview",
    )


@dashboard_bp.route("/health")
def health_check():
    """Health-check endpoint to verify the Flask app is running."""
    return jsonify({"status": "ok", "app": "DriftTrace"}), 200


@dashboard_bp.route("/settings")
def settings():
    """Render the DriftTrace settings and analyzer configuration page."""
    max_mb = current_app.config["MAX_UPLOAD_SIZE_BYTES"] // (1024 * 1024)
    return render_template(
        "settings.html",
        max_upload_mb=max_mb,
        active_page="settings",
        page_title="Settings",
        page_subtitle="Supported file types, upload limits, and storage configuration",
    )
