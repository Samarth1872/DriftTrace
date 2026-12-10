import os
from flask import Flask, jsonify

from backend.config import Config
from backend.database.db import init_db
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.history_routes import history_bp
from backend.routes.report_routes import report_bp
from backend.routes.scan_routes import scan_bp
from backend.routes.upload_routes import upload_bp


def create_app(config_class=Config):
    """Create and configure the Flask application instance."""
    app = Flask(
        __name__,
        template_folder=config_class.TEMPLATES_DIR,
        static_folder=config_class.STATIC_DIR,
    )
    app.config.from_object(config_class)

    for folder_key in ("UPLOAD_FOLDER", "EXTRACTED_FOLDER", "REPORTS_FOLDER"):
        os.makedirs(app.config[folder_key], exist_ok=True)

    init_db(app.config["DATABASE_PATH"])

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(scan_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(report_bp)

    @app.errorhandler(413)
    def handle_file_too_large(_error):
        max_mb = app.config.get("MAX_UPLOAD_SIZE_BYTES", 10 * 1024 * 1024) // (1024 * 1024)
        return jsonify({"error": f"File exceeds the maximum allowed size of {max_mb} MB."}), 413

    return app
