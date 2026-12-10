import os
import re
from typing import Any

from markdown_it import MarkdownIt

from backend.utils.file_handler import discover_supported_files

# Clearly defined regex patterns for supported Markdown documentation formats
HEADING_FUNC_PATTERN = re.compile(
    r"^(?:def\s+)?`?([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)`?(?:\s*[-–—:].*)?$"
)
HEADING_BARE_IDENT_PATTERN = re.compile(
    r"^(?:(def)\s+)?(`)?([A-Za-z_][A-Za-z0-9_]*)(`)?$"
)
NON_FUNCTION_HEADINGS = {
    "functions",
    "methods",
    "classes",
    "modules",
    "overview",
    "introduction",
    "installation",
    "setup",
    "usage",
    "examples",
    "features",
    "requirements",
    "license",
    "contributing",
    "changelog",
    "configuration",
    "testing",
    "tests",
    "summary",
    "faq",
    "notes",
    "api",
    "documentation",
    "references",
    "description",
    "parameters",
    "args",
    "arguments",
    "returns",
}
FUNCTION_SECTION_PARENTS = {"functions", "methods", "api", "api reference"}
LABELED_FUNC_PATTERN = re.compile(
    r"^(?:\*\*)?Function(?:\*\*)?\s*:\s*`?([A-Za-z_][A-Za-z0-9_]*)(?:\(([^)]*)\))?`?$",
    re.IGNORECASE,
)
INLINE_CODE_FUNC_PATTERN = re.compile(
    r"`([A-Za-z_][A-Za-z0-9_]*)\(([^)]*)\)`"
)
PARAM_SECTION_HEADER_PATTERN = re.compile(
    r"^(?:\*\*|__)?(?:Parameters|Args|Arguments|Params)(?:\*\*|__)?\s*:?$",
    re.IGNORECASE,
)
RETURNS_LINE_PATTERN = re.compile(
    r"^(?:\*\*|__)?Returns?(?:\*\*|__)?\s*:\s*(.+)$",
    re.IGNORECASE,
)
PARAM_ITEM_PATTERN = re.compile(
    r"^(?:\*\*|__|`)?\*{0,2}([A-Za-z_][A-Za-z0-9_]*)(?:\*\*|__|`)?"
    r"(?:\s*\([^)]*\))?(?:\s*[:\-–—].*)?$"
)


def _parse_signature_params(raw_params: str, line: int) -> list[dict[str, Any]]:
    """Extract parameter names from a comma-separated function signature string."""
    if not raw_params or not raw_params.strip():
        return []

    params: list[dict[str, Any]] = []
    for chunk in raw_params.split(","):
        token = chunk.strip()
        if not token or token in ("/", "*"):
            continue
        # Remove default value (e.g. timeout=30) and type annotation (e.g. name: str)
        token = token.split("=", 1)[0].strip()
        token = token.split(":", 1)[0].strip()
        token = token.lstrip("*")
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", token):
            params.append({"name": token, "line": line, "source": "signature"})
    return params


def _extract_param_from_list_item(item_text: str, line: int) -> dict[str, Any] | None:
    """Extract a parameter name from a Markdown list item if it matches the pattern."""
    first_line = item_text.strip().splitlines()[0].strip() if item_text.strip() else ""
    match = PARAM_ITEM_PATTERN.match(first_line)
    if not match:
        return None
    return {"name": match.group(1), "line": line, "source": "parameter_list"}


def _merge_parameters(
    existing: list[dict[str, Any]], new_params: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge parameter dicts without duplicating already-recorded parameter names."""
    seen = {p["name"] for p in existing}
    merged = list(existing)
    for param in new_params:
        if param["name"] not in seen:
            seen.add(param["name"])
            merged.append(param)
    return merged


def analyze_markdown_source(source_text: str, file_path: str = "<memory>") -> dict[str, Any]:
    """Parse Markdown text with markdown-it-py and extract structured documentation."""
    if not source_text or not source_text.strip():
        return {
            "file": file_path,
            "status": "empty",
            "error": None,
            "headings": [],
            "sections": [],
            "documented_functions": [],
            "code_examples": [],
        }

    md = MarkdownIt("commonmark")
    tokens = md.parse(source_text)

    headings: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    documented_functions: list[dict[str, Any]] = []
    code_examples: list[dict[str, Any]] = []

    current_section: str | None = None
    parent_section: str | None = None
    active_func: dict[str, Any] | None = None
    pending_heading_candidate: dict[str, Any] | None = None
    expecting_param_list = False
    in_list_depth = 0

    i = 0
    while i < len(tokens):
        token = tokens[i]
        start_line = (token.map[0] + 1) if token.map else None
        end_line = token.map[1] if token.map else None

        # 1. Headings & Sections
        if token.type == "heading_open":
            level = int(token.tag[1]) if token.tag.startswith("h") else 1
            inline_token = tokens[i + 1] if i + 1 < len(tokens) else None
            heading_text = inline_token.content.strip() if inline_token else ""

            if sections and sections[-1]["end_line"] is None and start_line is not None:
                sections[-1]["end_line"] = start_line - 1

            headings.append(
                {
                    "level": level,
                    "text": heading_text,
                    "line": start_line,
                    "file": file_path,
                }
            )
            sections.append(
                {
                    "heading": heading_text,
                    "level": level,
                    "line": start_line,
                    "end_line": None,
                    "file": file_path,
                }
            )

            current_section = heading_text
            if level <= 2:
                parent_section = heading_text.strip().lower()
            expecting_param_list = False
            active_func = None
            pending_heading_candidate = None

            # Check if heading documents a function signature, e.g. ### add_student()
            heading_match = HEADING_FUNC_PATTERN.match(heading_text)
            if heading_match:
                func_name = heading_match.group(1)
                raw_params = heading_match.group(2)
                active_func = {
                    "name": func_name,
                    "signature": f"{func_name}({raw_params.strip()})",
                    "parameters": _parse_signature_params(raw_params, start_line or 0),
                    "returns_doc": None,
                    "file": file_path,
                    "line": start_line,
                    "section": current_section,
                    "pattern": "heading_signature",
                }
                documented_functions.append(active_func)
            else:
                bare_match = HEADING_BARE_IDENT_PATTERN.match(heading_text)
                if bare_match:
                    has_def, open_tick, func_name, close_tick = bare_match.groups()
                    is_backticked = bool(open_tick and close_tick)
                    if func_name.lower() not in NON_FUNCTION_HEADINGS:
                        is_snake_or_lower = "_" in func_name or func_name.islower()
                        under_func_parent = (
                            level >= 3 and parent_section in FUNCTION_SECTION_PARENTS
                        )
                        candidate = {
                            "name": func_name,
                            "signature": f"{func_name}()",
                            "parameters": [],
                            "returns_doc": None,
                            "file": file_path,
                            "line": start_line,
                            "section": current_section,
                            "pattern": "heading_name",
                        }
                        if has_def or is_backticked or is_snake_or_lower or under_func_parent:
                            active_func = candidate
                            documented_functions.append(active_func)
                        else:
                            # Promote if Parameters:/Returns: appears in this section
                            pending_heading_candidate = candidate

            i += 3  # skip heading_open, inline, heading_close
            continue

        # 2. Paragraphs (parameter section headers, labeled functions, inline code calls)
        if token.type == "paragraph_open" and in_list_depth == 0:
            inline_token = tokens[i + 1] if i + 1 < len(tokens) else None
            para_text = inline_token.content.strip() if inline_token else ""

            if PARAM_SECTION_HEADER_PATTERN.match(para_text):
                expecting_param_list = True
                if active_func is None and pending_heading_candidate is not None:
                    active_func = pending_heading_candidate
                    documented_functions.append(active_func)
                    pending_heading_candidate = None
            else:
                expecting_param_list = False

                returns_match = RETURNS_LINE_PATTERN.match(para_text)
                if returns_match:
                    if active_func is None and pending_heading_candidate is not None:
                        active_func = pending_heading_candidate
                        documented_functions.append(active_func)
                        pending_heading_candidate = None
                    if active_func is not None:
                        active_func["returns_doc"] = {
                            "text": returns_match.group(1).strip(),
                            "line": start_line,
                        }
                    i += 1
                    continue

                labeled_match = LABELED_FUNC_PATTERN.match(para_text)
                if labeled_match:
                    func_name = labeled_match.group(1)
                    raw_params = labeled_match.group(2) or ""
                    active_func = {
                        "name": func_name,
                        "signature": f"{func_name}({raw_params.strip()})",
                        "parameters": _parse_signature_params(raw_params, start_line or 0),
                        "returns_doc": None,
                        "file": file_path,
                        "line": start_line,
                        "section": current_section,
                        "pattern": "labeled_function",
                    }
                    documented_functions.append(active_func)
                else:
                    for match in INLINE_CODE_FUNC_PATTERN.finditer(para_text):
                        func_name = match.group(1)
                        raw_params = match.group(2)
                        func_entry = {
                            "name": func_name,
                            "signature": f"{func_name}({raw_params.strip()})",
                            "parameters": _parse_signature_params(raw_params, start_line or 0),
                            "returns_doc": None,
                            "file": file_path,
                            "line": start_line,
                            "section": current_section,
                            "pattern": "inline_code_signature",
                        }
                        documented_functions.append(func_entry)
                        active_func = func_entry

        # 3. Bullet / Ordered Lists (capture Parameters: list items)
        if token.type in ("bullet_list_open", "ordered_list_open"):
            in_list_depth += 1
        elif token.type in ("bullet_list_close", "ordered_list_close"):
            in_list_depth = max(0, in_list_depth - 1)
            if in_list_depth == 0:
                expecting_param_list = False

        if token.type == "list_item_open" and expecting_param_list and active_func is not None:
            # Find the inline content of this list item
            j = i + 1
            while j < len(tokens) and tokens[j].type != "list_item_close":
                if tokens[j].type == "inline":
                    item_line = (tokens[j].map[0] + 1) if tokens[j].map else start_line
                    param = _extract_param_from_list_item(tokens[j].content, item_line or 0)
                    if param:
                        active_func["parameters"] = _merge_parameters(
                            active_func["parameters"], [param]
                        )
                    break
                j += 1

        # 4. Code Examples (fenced and indented code blocks)
        if token.type in ("fence", "code_block"):
            language = token.info.strip() if token.info else None
            code_examples.append(
                {
                    "language": language or None,
                    "code": token.content,
                    "line": start_line,
                    "end_line": end_line,
                    "file": file_path,
                    "section": current_section,
                }
            )

        i += 1

    if sections and sections[-1]["end_line"] is None:
        sections[-1]["end_line"] = len(source_text.splitlines())

    return {
        "file": file_path,
        "status": "ok",
        "error": None,
        "headings": headings,
        "sections": sections,
        "documented_functions": documented_functions,
        "code_examples": code_examples,
    }


def analyze_markdown_file(file_path: str, base_dir: str | None = None) -> dict[str, Any]:
    """Read a Markdown file from disk and analyze it safely."""
    display_path = (
        os.path.relpath(file_path, base_dir).replace("\\", "/")
        if base_dir
        else file_path
    )

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except (UnicodeDecodeError, OSError) as exc:
        return {
            "file": display_path,
            "status": "read_error",
            "error": {"message": str(exc)},
            "headings": [],
            "sections": [],
            "documented_functions": [],
            "code_examples": [],
        }

    return analyze_markdown_source(content, file_path=display_path)


def analyze_markdown_project(
    project_dir: str,
    markdown_files: list[str] | None = None,
) -> dict[str, Any]:
    """Analyze README.md and all other .md files in an extracted project directory."""
    if markdown_files is None:
        _, markdown_files = discover_supported_files(project_dir)

    # Prioritize README.md (case-insensitive) at the top of the scan list
    ordered_files = sorted(
        markdown_files,
        key=lambda p: (0 if os.path.basename(p).lower() == "readme.md" else 1, p),
    )

    file_results: list[dict[str, Any]] = []
    total_headings = 0
    total_documented_functions = 0
    total_code_examples = 0
    empty_files = 0
    error_files = 0

    for rel_path in ordered_files:
        full_path = os.path.join(project_dir, rel_path)
        result = analyze_markdown_file(full_path, base_dir=project_dir)
        file_results.append(result)

        if result["status"] == "empty":
            empty_files += 1
        elif result["status"] != "ok":
            error_files += 1
        else:
            total_headings += len(result["headings"])
            total_documented_functions += len(result["documented_functions"])
            total_code_examples += len(result["code_examples"])

    return {
        "summary": {
            "files_scanned": len(ordered_files),
            "empty_files": empty_files,
            "files_with_errors": error_files,
            "total_headings": total_headings,
            "total_documented_functions": total_documented_functions,
            "total_code_examples": total_code_examples,
        },
        "files": file_results,
    }
