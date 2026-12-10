import io
import os
from html import escape
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def format_scan_report_text(report: dict[str, Any]) -> str:
    """Format a saved SQLite scan report into a downloadable plain-text report."""
    scan = report["scan"]
    issues = report.get("issues", [])

    lines = [
        "DRIFTTRACE SCAN REPORT",
        "",
        f"Project: {scan['project_name']}",
        f"Scanned At: {scan['scanned_at']}",
        "",
        "Files Analyzed:",
        f"Python Files: {scan['python_files_count']}",
        f"Markdown Files: {scan['markdown_files_count']}",
        "",
        "Issues Found:",
        f"High: {scan['high_severity']}",
        f"Medium: {scan['medium_severity']}",
        f"Low: {scan['low_severity']}",
        "",
        f"Documentation Freshness: {scan['freshness_score']}%",
        "Note: Heuristic score based on automated pattern checks; not a guarantee of documentation correctness.",
        "",
        "Detected Issues:",
        "",
    ]

    if not issues:
        lines.append("No pattern-based inconsistencies detected.")
        return "\n".join(lines) + "\n"

    for idx, issue in enumerate(issues, start=1):
        lines.append(f"{idx}. {issue['title']}")
        if issue.get("function_name"):
            lines.append(f"   Function: {issue['function_name']}()")
        if issue.get("source_file"):
            lines.append(f"   Source: {issue['source_file']}")
        doc_file_val = issue.get("doc_file")
        if not doc_file_val and scan.get("markdown_files_count", 0) == 0:
            doc_file_val = "No Markdown files found"
        if doc_file_val:
            lines.append(f"   Documentation: {doc_file_val}")
        lines.append(f"   Details: {issue['description']}")
        lines.append(f"   Code Evidence: {issue['source_evidence']}")
        lines.append(f"   Doc Evidence: {issue['doc_evidence']}")
        lines.append(f"   Severity: {issue['severity']}")
        lines.append("")

    return "\n".join(lines)


def format_scan_report_pdf(report: dict[str, Any]) -> bytes:
    """Generate a clean, structured PDF scan report using ReportLab."""
    scan = report["scan"]
    issues = report.get("issues", [])

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title=f"DriftTrace Scan Report - {scan['project_name']}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DriftTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "DriftSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=14,
    )
    section_style = ParagraphStyle(
        "DriftSection",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#1e293b"),
        spaceBefore=12,
        spaceAfter=8,
    )
    body_style = ParagraphStyle(
        "DriftBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1e293b"),
    )
    note_style = ParagraphStyle(
        "DriftNote",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#64748b"),
        spaceBefore=6,
        spaceAfter=10,
    )

    elements: list[Any] = [
        Paragraph("DRIFTTRACE SCAN REPORT", title_style),
        Paragraph(
            f"Project: <b>{escape(str(scan['project_name']))}</b> &nbsp;|&nbsp; "
            f"Scan #{scan['id']} &nbsp;|&nbsp; Scanned At: {escape(str(scan['scanned_at']))}",
            subtitle_style,
        ),
    ]

    # Summary Metrics Table
    summary_data = [
        ["Python Files", "Markdown Files", "Total Issues", "High", "Medium", "Low", "Freshness"],
        [
            str(scan["python_files_count"]),
            str(scan["markdown_files_count"]),
            str(scan["total_issues"]),
            str(scan["high_severity"]),
            str(scan["medium_severity"]),
            str(scan["low_severity"]),
            f"{scan['freshness_score']}%",
        ],
    ]
    summary_table = Table(summary_data, colWidths=[1.0 * inch] * 7)
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 1), (-1, 1), 10.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(
        Paragraph(
            "Note: Documentation Freshness is a heuristic score based on automated pattern checks "
            "and is not a guarantee of documentation correctness.",
            note_style,
        )
    )

    elements.append(Paragraph("Detected Issues", section_style))

    if not issues:
        elements.append(Paragraph("No pattern-based inconsistencies were detected in this scan.", body_style))
    else:
        for idx, issue in enumerate(issues, start=1):
            sev = issue["severity"]
            sev_color = (
                "#b91c1c" if sev == "High" else "#b45309" if sev == "Medium" else "#1d4ed8"
            )
            fn_line = f"Function: <b>{escape(str(issue['function_name']))}()</b> &nbsp;|&nbsp; " if issue.get("function_name") else ""
            src_file = escape(str(issue.get("source_file") or "—"))
            raw_doc_file = issue.get("doc_file")
            if not raw_doc_file and scan.get("markdown_files_count", 0) == 0:
                raw_doc_file = "No Markdown files found"
            doc_file = escape(str(raw_doc_file or "—"))

            issue_block = [
                [
                    Paragraph(
                        f"<b>{idx}. {escape(str(issue['title']))}</b>",
                        body_style,
                    ),
                    Paragraph(
                        f"<font color='{sev_color}'><b>{escape(sev)}</b></font>",
                        body_style,
                    ),
                ],
                [
                    Paragraph(
                        f"{fn_line}Source: <code>{src_file}</code> &nbsp;|&nbsp; Docs: <code>{doc_file}</code><br/>"
                        f"{escape(str(issue['description']))}<br/>"
                        f"<b>Code Evidence:</b> {escape(str(issue['source_evidence']))}<br/>"
                        f"<b>Doc Evidence:</b> {escape(str(issue['doc_evidence']))}",
                        body_style,
                    ),
                    "",
                ],
            ]
            issue_table = Table(issue_block, colWidths=[6.2 * inch, 0.9 * inch])
            issue_table.setStyle(
                TableStyle(
                    [
                        ("SPAN", (0, 1), (1, 1)),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#cbd5e1")),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.4, colors.HexColor("#cbd5e1")),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            elements.append(issue_table)
            elements.append(Spacer(1, 8))

    doc.build(elements)
    return buffer.getvalue()


def save_report_file(reports_dir: str, filename: str, content: bytes | str) -> str:
    """Persist a generated report file inside storage/reports and return its path."""
    os.makedirs(reports_dir, exist_ok=True)
    target_path = os.path.join(reports_dir, filename)
    mode = "wb" if isinstance(content, bytes) else "w"
    kwargs = {} if isinstance(content, bytes) else {"encoding": "utf-8"}
    with open(target_path, mode, **kwargs) as f:
        f.write(content)
    return target_path
