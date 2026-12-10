import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator


@contextmanager
def get_connection(db_path: str) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with foreign keys enabled, commit/rollback, and close it."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    """Create the projects, scans, issues, and scan_languages tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                project_folder TEXT NOT NULL,
                python_files_count INTEGER NOT NULL DEFAULT 0,
                markdown_files_count INTEGER NOT NULL DEFAULT 0,
                total_source_files INTEGER NOT NULL DEFAULT 0,
                total_issues INTEGER NOT NULL DEFAULT 0,
                high_severity INTEGER NOT NULL DEFAULT 0,
                medium_severity INTEGER NOT NULL DEFAULT 0,
                low_severity INTEGER NOT NULL DEFAULT 0,
                freshness_score INTEGER NOT NULL DEFAULT 0,
                freshness_status TEXT NOT NULL,
                scanned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS scan_languages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER NOT NULL,
                language TEXT NOT NULL,
                file_count INTEGER NOT NULL DEFAULT 0,
                functions_found INTEGER NOT NULL DEFAULT 0,
                classes_found INTEGER NOT NULL DEFAULT 0,
                methods_found INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (scan_id) REFERENCES scans(id) ON DELETE CASCADE,
                UNIQUE(scan_id, language)
            );

            CREATE TABLE IF NOT EXISTS issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER NOT NULL,
                rule_id TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                severity TEXT NOT NULL CHECK (severity IN ('High', 'Medium', 'Low')),
                source_file TEXT,
                doc_file TEXT,
                function_name TEXT,
                source_evidence TEXT NOT NULL,
                doc_evidence TEXT NOT NULL,
                source_language TEXT,
                FOREIGN KEY (scan_id) REFERENCES scans(id) ON DELETE CASCADE
            );
            """
        )

        # Migration: Add new columns if they don't exist (for existing databases)
        _migrate_schema(conn)


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply schema migrations for existing databases."""
    # Check and add total_source_files column to scans
    columns = [row[1] for row in conn.execute("PRAGMA table_info(scans);").fetchall()]
    if "total_source_files" not in columns:
        conn.execute("ALTER TABLE scans ADD COLUMN total_source_files INTEGER NOT NULL DEFAULT 0;")

    # Check and add source_language column to issues
    issue_columns = [row[1] for row in conn.execute("PRAGMA table_info(issues);").fetchall()]
    if "source_language" not in issue_columns:
        conn.execute("ALTER TABLE issues ADD COLUMN source_language TEXT;")

    # Create scan_languages table if not exists (handled by CREATE TABLE IF NOT EXISTS above)


def save_scan_result(
    db_path: str,
    *,
    project_name: str,
    project_folder: str,
    python_files_count: int,
    markdown_files_count: int,
    consistency_report: dict[str, Any],
    files_by_language: dict[str, int] | None = None,
    language_details: dict[str, dict[str, int]] | None = None,
) -> int:
    """
    Save project, scan metadata, freshness score, and detected issues. Returns scan_id.

    Args:
        db_path: Path to SQLite database
        project_name: Project name
        project_folder: Project folder identifier
        python_files_count: Number of Python files (for backward compatibility)
        markdown_files_count: Number of Markdown files
        consistency_report: Consistency check results
        files_by_language: Optional dict mapping language -> file count
        language_details: Optional dict mapping language -> {functions, classes, methods, errors}
    """
    summary = consistency_report["summary"]
    issues = consistency_report.get("issues", [])

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO projects (name) VALUES (?);",
            (project_name,),
        )
        project_row = conn.execute(
            "SELECT id FROM projects WHERE name = ?;",
            (project_name,),
        ).fetchone()
        project_id = project_row["id"]

        # Calculate total source files (non-markdown)
        total_source_files = 0
        if files_by_language:
            total_source_files = sum(
                count for lang, count in files_by_language.items() if lang != "Markdown"
            )
        else:
            total_source_files = python_files_count

        cursor = conn.execute(
            """
            INSERT INTO scans (
                project_id,
                project_folder,
                python_files_count,
                markdown_files_count,
                total_source_files,
                total_issues,
                high_severity,
                medium_severity,
                low_severity,
                freshness_score,
                freshness_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                project_id,
                project_folder,
                python_files_count,
                markdown_files_count,
                total_source_files,
                summary["total_issues"],
                summary["high_severity"],
                summary["medium_severity"],
                summary["low_severity"],
                summary["freshness_score"],
                summary.get("freshness_status", "issues_detected"),
            ),
        )
        scan_id = cursor.lastrowid

        # Save language-specific details
        if files_by_language:
            for language, file_count in files_by_language.items():
                if language == "Markdown":
                    continue
                details = language_details.get(language, {}) if language_details else {}
                conn.execute(
                    """
                    INSERT OR REPLACE INTO scan_languages (
                        scan_id, language, file_count, functions_found,
                        classes_found, methods_found, error_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        scan_id,
                        language,
                        file_count,
                        details.get("functions", 0),
                        details.get("classes", 0),
                        details.get("methods", 0),
                        details.get("errors", 0),
                    ),
                )

        if issues:
            conn.executemany(
                """
                INSERT INTO issues (
                    scan_id,
                    rule_id,
                    title,
                    description,
                    severity,
                    source_file,
                    doc_file,
                    function_name,
                    source_evidence,
                    doc_evidence,
                    source_language
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        scan_id,
                        issue.get("rule_id", "unknown"),
                        issue["title"],
                        issue["description"],
                        issue["severity"],
                        issue.get("source_file"),
                        issue.get("doc_file"),
                        issue.get("function_name"),
                        issue["source_evidence"],
                        issue["doc_evidence"],
                        issue.get("source_language"),
                    )
                    for issue in issues
                ],
            )

        return int(scan_id)


def get_dashboard_summary(db_path: str) -> dict[str, Any]:
    """Return aggregate statistics across all stored projects and scans."""
    with get_connection(db_path) as conn:
        project_count = conn.execute("SELECT COUNT(*) AS cnt FROM projects;").fetchone()["cnt"]
        scan_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_scans,
                COALESCE(SUM(total_issues), 0) AS total_issues,
                COALESCE(SUM(high_severity), 0) AS high_severity,
                COALESCE(SUM(medium_severity), 0) AS medium_severity,
                COALESCE(SUM(low_severity), 0) AS low_severity,
                ROUND(COALESCE(AVG(freshness_score), 0)) AS avg_freshness
            FROM scans;
            """
        ).fetchone()

    return {
        "projects_scanned": int(project_count),
        "total_scans": int(scan_stats["total_scans"]),
        "total_issues": int(scan_stats["total_issues"]),
        "high_severity": int(scan_stats["high_severity"]),
        "medium_severity": int(scan_stats["medium_severity"]),
        "low_severity": int(scan_stats["low_severity"]),
        "avg_freshness": int(scan_stats["avg_freshness"]),
    }


def get_scan_history(db_path: str, limit: int = 50) -> list[dict[str, Any]]:
    """Retrieve recent scan records joined with project names."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                s.id,
                p.name AS project_name,
                s.project_folder,
                s.python_files_count,
                s.markdown_files_count,
                s.total_source_files,
                s.total_issues,
                s.high_severity,
                s.medium_severity,
                s.low_severity,
                s.freshness_score,
                s.freshness_status,
                s.scanned_at
            FROM scans s
            INNER JOIN projects p ON s.project_id = p.id
            ORDER BY s.id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()

    return [dict(row) for row in rows]


def get_scan_report(db_path: str, scan_id: int) -> dict[str, Any] | None:
    """Retrieve a specific scan record and its detected issues, or None if not found."""
    with get_connection(db_path) as conn:
        scan_row = conn.execute(
            """
            SELECT
                s.id,
                p.name AS project_name,
                s.project_folder,
                s.python_files_count,
                s.markdown_files_count,
                s.total_source_files,
                s.total_issues,
                s.high_severity,
                s.medium_severity,
                s.low_severity,
                s.freshness_score,
                s.freshness_status,
                s.scanned_at
            FROM scans s
            INNER JOIN projects p ON s.project_id = p.id
            WHERE s.id = ?;
            """,
            (scan_id,),
        ).fetchone()

        if scan_row is None:
            return None

        # Get language details
        lang_rows = conn.execute(
            """
            SELECT language, file_count, functions_found, classes_found, methods_found, error_count
            FROM scan_languages
            WHERE scan_id = ?;
            """,
            (scan_id,),
        ).fetchall()

        issue_rows = conn.execute(
            """
            SELECT
                id,
                rule_id,
                title,
                description,
                severity,
                source_file,
                doc_file,
                function_name,
                source_evidence,
                doc_evidence,
                source_language
            FROM issues
            WHERE scan_id = ?
            ORDER BY
                CASE severity
                    WHEN 'High' THEN 1
                    WHEN 'Medium' THEN 2
                    ELSE 3
                END,
                id ASC;
            """,
            (scan_id,),
        ).fetchall()

    return {
        "scan": dict(scan_row),
        "languages": [dict(row) for row in lang_rows],
        "issues": [dict(row) for row in issue_rows],
    }


def delete_scan(db_path: str, scan_id: int) -> dict[str, Any] | None:
    """Delete a single scan (cascading to issues) and remove orphaned project rows."""
    with get_connection(db_path) as conn:
        scan_row = conn.execute(
            "SELECT id, project_id, project_folder FROM scans WHERE id = ?;",
            (scan_id,),
        ).fetchone()
        if scan_row is None:
            return None

        project_id = scan_row["project_id"]
        project_folder = scan_row["project_folder"]

        conn.execute("DELETE FROM scans WHERE id = ?;", (scan_id,))

        remaining_for_project = conn.execute(
            "SELECT COUNT(*) AS cnt FROM scans WHERE project_id = ?;",
            (project_id,),
        ).fetchone()["cnt"]
        if remaining_for_project == 0:
            conn.execute("DELETE FROM projects WHERE id = ?;", (project_id,))

        remaining_for_folder = conn.execute(
            "SELECT COUNT(*) AS cnt FROM scans WHERE project_folder = ?;",
            (project_folder,),
        ).fetchone()["cnt"]

    return {
        "deleted_scan_id": scan_id,
        "project_folder": project_folder,
        "folder_in_use": remaining_for_folder > 0,
    }


def clear_all_scans(db_path: str) -> dict[str, Any]:
    """Delete all scan records, issues, and projects from SQLite."""
    with get_connection(db_path) as conn:
        folder_rows = conn.execute("SELECT DISTINCT project_folder FROM scans;").fetchall()
        project_folders = [row["project_folder"] for row in folder_rows]

        conn.execute("DELETE FROM issues;")
        conn.execute("DELETE FROM scan_languages;")
        deleted_scans = conn.execute("DELETE FROM scans;").rowcount
        conn.execute("DELETE FROM projects;")

    return {
        "deleted_scans_count": int(deleted_scans),
        "project_folders": project_folders,
    }