import os
from flask import Blueprint, current_app, jsonify, request

from backend.services.scan_service import run_and_save_analysis
from backend.utils.file_handler import process_project_upload
from backend.utils.validators import UploadValidationError

upload_bp = Blueprint("upload", __name__)


@upload_bp.route("/api/upload/inspect", methods=["POST"])
def inspect_project_upload():
    """Validate, extract, and return a pre-scan compatibility summary before analysis."""
    uploaded_file = request.files.get("project_zip")
    upload_root = current_app.config["UPLOAD_FOLDER"]
    extracted_root = current_app.config["EXTRACTED_FOLDER"]
    max_size = current_app.config["MAX_UPLOAD_SIZE_BYTES"]

    try:
        upload_result = process_project_upload(
            uploaded_file,
            upload_root,
            extracted_root,
            max_size,
        )
        return jsonify(upload_result), 200
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), 400


@upload_bp.route("/api/upload", methods=["POST"])
def upload_project():
    """Upload a project ZIP, run multi-language analysis, and save results to SQLite."""
    uploaded_file = request.files.get("project_zip")
    upload_root = current_app.config["UPLOAD_FOLDER"]
    extracted_root = current_app.config["EXTRACTED_FOLDER"]
    max_size = current_app.config["MAX_UPLOAD_SIZE_BYTES"]
    db_path = current_app.config["DATABASE_PATH"]

    try:
        upload_result = process_project_upload(
            uploaded_file,
            upload_root,
            extracted_root,
            max_size,
        )
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    extract_dir = os.path.join(extracted_root, upload_result["project_id"], "source")
    scan_id, consistency_report = run_and_save_analysis(
        db_path,
        extract_dir,
        project_name=upload_result["project_name"],
        project_id=upload_result["project_id"],
        files_by_language=upload_result.get("files_by_language"),
    )

    return (
        jsonify(
            {
                "scan_id": scan_id,
                "project_name": upload_result["project_name"],
                "project_id": upload_result["project_id"],
                "files_by_language": upload_result.get("files_by_language", {}),
                "python_files_count": upload_result["python_files_count"],
                "markdown_files_count": upload_result["markdown_files_count"],
                "unsupported_files_count": upload_result["unsupported_files_count"],
                "unsupported_by_language": upload_result["unsupported_by_language"],
                "supported_analysis": upload_result["supported_analysis"],
                "warning": upload_result["warning"],
                "summary": consistency_report["summary"],
                "issues": consistency_report["issues"],
            }
        ),
        200,
    )