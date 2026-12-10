import io
import os
import shutil
import tempfile
import unittest
import zipfile

from backend.app import create_app
from backend.config import Config
from backend.database.db import (
    get_dashboard_summary,
    get_scan_history,
    get_scan_report,
    init_db,
    save_scan_result,
)
from backend.utils.file_handler import cleanup_project_folder


def _make_zip_bytes(entries: dict[str, str]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    buf.seek(0)
    return buf


class TestRoutesAndDatabase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, "test.db")
        self.upload_dir = os.path.join(self.tmpdir, "uploads")
        self.extracted_dir = os.path.join(self.tmpdir, "extracted_projects")
        self.reports_dir = os.path.join(self.tmpdir, "reports")
        for d in (self.upload_dir, self.extracted_dir, self.reports_dir):
            os.makedirs(d, exist_ok=True)
        init_db(self.db_path)

        class TestConfig(Config):
            DATABASE_PATH = self.db_path
            UPLOAD_FOLDER = self.upload_dir
            EXTRACTED_FOLDER = self.extracted_dir
            REPORTS_FOLDER = self.reports_dir
            MAX_UPLOAD_SIZE_BYTES = 1024 * 1024
            MAX_CONTENT_LENGTH = 1024 * 1024

        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_frontend_pages_and_static_assets_load(self):
        for route in ("/", "/new-scan", "/scan-results", "/scan-history", "/reports", "/settings", "/health"):
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f"Route {route} failed")

        for asset in (
            "/static/css/style.css",
            "/static/css/dashboard.css",
            "/static/css/components.css",
            "/static/js/main.js",
            "/static/js/dashboard.js",
            "/static/js/upload.js",
            "/static/js/reports.js",
        ):
            res = self.client.get(asset)
            self.assertEqual(res.status_code, 200, f"Asset {asset} failed")

    def test_save_retrieve_and_sql_injection_safety(self):
        malicious_name = "demo'; DROP TABLE scans;--"
        report = {
            "summary": {
                "total_issues": 1,
                "high_severity": 1,
                "medium_severity": 0,
                "low_severity": 0,
                "freshness_score": 85,
                "freshness_status": "issues_detected",
            },
            "issues": [
                {
                    "rule_id": "missing_required_parameter",
                    "title": "Missing Documented Parameter",
                    "description": "Parameter 'email' is missing from docs.",
                    "severity": "High",
                    "source_file": "students.py",
                    "doc_file": "README.md",
                    "function_name": "add_student",
                    "source_evidence": "Line 1: def add_student(name, email)",
                    "doc_evidence": "Line 5: add_student(name)",
                }
            ],
        }
        scan_id = save_scan_result(
            self.db_path,
            project_name=malicious_name,
            project_folder="demo_safe",
            python_files_count=1,
            markdown_files_count=1,
            consistency_report=report,
        )
        self.assertGreater(scan_id, 0)
        summary = get_dashboard_summary(self.db_path)
        self.assertEqual(summary["projects_scanned"], 1)
        history = get_scan_history(self.db_path)
        self.assertEqual(history[0]["project_name"], malicious_name)
        loaded = get_scan_report(self.db_path, scan_id)
        self.assertEqual(len(loaded["issues"]), 1)

    def test_full_pipeline_two_step_inspect_analyze_and_pdf_txt_reports(self):
        zip_buf = _make_zip_bytes(
            {
                "student.py": "def add_student(name, email, usn):\n    return name\n\ndef delete_student(usn):\n    pass\n",
                "README.md": "# Student System\n\n### add_student\n\nParameters:\n- name\n- email\n\n### update_student\n\nParameters:\n- usn\n",
                "app.ts": "function main() { return 42; }",  # TypeScript is unsupported
                "__pycache__/ignored.pyc": "bin",
            }
        )
        inspect_res = self.client.post(
            "/api/upload/inspect",
            data={"project_zip": (zip_buf, "student_sys.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(inspect_res.status_code, 200)
        inspected = inspect_res.get_json()
        self.assertEqual(inspected["python_files_count"], 1)
        self.assertEqual(inspected["markdown_files_count"], 1)
        self.assertEqual(inspected["unsupported_files_count"], 1)
        self.assertEqual(inspected["unsupported_by_language"], {"TypeScript": 1})
        self.assertIn("not analyzed", inspected["warning"])

        analyze_res = self.client.post(
            "/api/analyze",
            json={"project_id": inspected["project_id"], "project_name": inspected["project_name"]},
        )
        self.assertEqual(analyze_res.status_code, 200)
        analyzed = analyze_res.get_json()
        scan_id = analyzed["scan_id"]
        self.assertEqual(analyzed["summary"]["total_issues"], 3)

        # HTML pages render the saved scan
        self.assertEqual(self.client.get(f"/scan-results/{scan_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/reports/{scan_id}").status_code, 200)

        # TXT and PDF exports work and save into storage/reports
        txt_res = self.client.get(f"/api/scans/{scan_id}/download")
        self.assertEqual(txt_res.status_code, 200)
        self.assertIn(b"DRIFTTRACE SCAN REPORT", txt_res.data)
        self.assertIn(b"Documentation: README.md", txt_res.data)

        pdf_res = self.client.get(f"/api/scans/{scan_id}/download/pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.mimetype, "application/pdf")
        self.assertTrue(pdf_res.data.startswith(b"%PDF-"))
        self.assertTrue(
            any(fname.endswith(".pdf") for fname in os.listdir(self.reports_dir))
        )

    def test_delete_individual_scan_and_clear_all_history(self):
        def upload_one(name: str, code: str):
            buf = _make_zip_bytes({"app.py": code, "README.md": "# Doc\n"})
            return self.client.post(
                "/api/upload",
                data={"project_zip": (buf, name)},
                content_type="multipart/form-data",
            ).get_json()

        d1 = upload_one("proj_one.zip", "def f1():\n    return 1\n")
        d2 = upload_one("proj_two.zip", "def f2():\n    return 2\n")

        f1 = os.path.join(self.extracted_dir, d1["project_id"])
        f2 = os.path.join(self.extracted_dir, d2["project_id"])
        self.assertTrue(os.path.isdir(f1))
        self.assertTrue(os.path.isdir(f2))

        del1 = self.client.delete(f"/api/scans/{d1['scan_id']}")
        self.assertEqual(del1.status_code, 200)
        self.assertFalse(os.path.exists(f1))
        self.assertTrue(os.path.isdir(f2))
        self.assertEqual(self.client.get(f"/api/scans/{d1['scan_id']}").status_code, 404)

        clear_res = self.client.delete("/api/scans")
        self.assertEqual(clear_res.status_code, 200)
        self.assertFalse(os.path.exists(f2))
        self.assertTrue(os.path.isfile(self.db_path))

        empty_data = self.client.get("/api/scans").get_json()
        self.assertEqual(empty_data["scans"], [])
        self.assertEqual(empty_data["summary"]["projects_scanned"], 0)

        # New scan still saves normally after clearing history
        d3 = upload_one("proj_three.zip", "def f3():\n    return 3\n")
        self.assertIn("scan_id", d3)
        self.assertEqual(len(self.client.get("/api/scans").get_json()["scans"]), 1)

    def test_security_invalid_uploads_and_cleanup_safety(self):
        # Traversal
        r1 = self.client.post(
            "/api/upload",
            data={"project_zip": (_make_zip_bytes({"../../evil.py": "x=1"}), "evil.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r1.status_code, 400)

        # Unsupported-only project (TypeScript is not supported)
        r2 = self.client.post(
            "/api/upload/inspect",
            data={"project_zip": (_make_zip_bytes({"app.ts": "function main() { return 42; }"}), "ts.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r2.status_code, 400)
        self.assertIn("TypeScript (1)", r2.get_json()["error"])

        # Oversized payload
        big_data = io.BytesIO(b"0" * (1024 * 1024 + 256))
        r3 = self.client.post(
            "/api/upload",
            data={"project_zip": (big_data, "big.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r3.status_code, 413)

        # Cleanup safety
        self.assertFalse(cleanup_project_folder(self.extracted_dir, ".."))
        self.assertFalse(cleanup_project_folder(self.extracted_dir, "."))
        self.assertFalse(cleanup_project_folder(self.extracted_dir, "../outside"))


if __name__ == "__main__":
    unittest.main()
