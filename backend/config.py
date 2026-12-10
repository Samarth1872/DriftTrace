import os


class Config:
    """Base configuration for the DriftTrace Flask application."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
    TEMPLATES_DIR = os.path.join(FRONTEND_DIR, "templates")
    STATIC_DIR = os.path.join(FRONTEND_DIR, "static")

    STORAGE_DIR = os.path.join(BASE_DIR, "storage")
    UPLOAD_FOLDER = os.path.join(STORAGE_DIR, "uploads")
    EXTRACTED_FOLDER = os.path.join(STORAGE_DIR, "extracted_projects")
    REPORTS_FOLDER = os.path.join(STORAGE_DIR, "reports")

    DATABASE_PATH = os.path.join(BASE_DIR, "instance", "drifttrace.db")

    # Upload validation settings (10 MB max ZIP size)
    MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
    MAX_CONTENT_LENGTH = MAX_UPLOAD_SIZE_BYTES
    ALLOWED_EXTENSIONS = {".zip"}
