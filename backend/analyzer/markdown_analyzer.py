"""
Markdown documentation analyzer - updated to use base analyzer interface.
"""

import os
import re
from typing import Any

from markdown_it import MarkdownIt

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    FunctionInfo,
    Parameter,
)


class MarkdownAnalyzer(BaseAnalyzer):
    """Analyzer for Markdown documentation files."""

    language_name = "Markdown"
    file_extensions = [".md", ".markdown"]

    # Regex patterns (from original doc_analyzer.py)
    HEADING_FUNC_PATTERN = re.compile(
        r"^(?:def\s+)?`?([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)`?(?:\s*[-–—:].*)?$"
    )
    HEADING_BARE_IDENT_PATTERN = re.compile(
        r"^(?:(def)\s+)?(`)?([A-Za-z_][A-Za-z0-9_]*)(`)?$"
    )
    NON_FUNCTION_HEADINGS = {
        "functions", "methods", "classes", "modules", "overview", "introduction",
        "installation", "setup", "usage", "examples", "features", "requirements",
        "license", "contributing", "changelog", "configuration", "testing", "tests",
        "summary", "faq", "notes", "api", "documentation", "references", "description",
        "parameters", "args", "arguments", "returns",
    }
    FUNCTION_SECTION_PARENTS = {"functions", "methods", "api", "api reference"}
    LABELED_FUNC_PATTERN = re.compile(
        r"^(?:\*\*)?Function(?:\*\*)?\s*:\s*`?([A-Za-z_][A-Za-z0-9_]*)(?:\(([^)]*)\))?`?$",
        re.IGNORECASE,
    )
    INLINE_CODE_FUNC_PATTERN = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)\(([^)]*)\)`")
    PARAM_SECTION_HEADER_PATTERN = re.compile(
        r"^(?:\*\*|__)?(?:Parameters|Args|Arguments|Params)(?:\*\*|__)?\s*:?$",
        re.IGNORECASE,
    )
    RETURNS_LINE_PATTERN = re.compile(
        r"^(?:\*\*|__)?Returns?(?:\*\*|__)?\s*:\s*(.+)$", re.IGNORECASE
    )
    PARAM_ITEM_PATTERN = re.compile(
        r"^(?:\*\*|__|`)?\*{0,2}([A-Za-z_][A-Za-z0-9_]*)(?:\*\*|__|`)?"
        r"(?:\s*\([^)]*\))?(?:\s*[:\-–—].*)?$"
    )

    def analyze_source(self, source_text: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse Markdown text and extract documented functions."""
        if not source_text or not source_text.strip():
            return AnalysisResult(
                file=file_path,
                status="empty",
                error=None,
                language=self.language_name,
            )

        md = MarkdownIt("commonmark")
        tokens = md.parse(source_text)

        documented_functions: list[FunctionInfo] = []
        headings: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []
        code_examples: list[dict[str, Any]] = []

        current_section: str | None = None
        parent_section: str | None = None
        active_func: FunctionInfo | None = None
        pending_heading_candidate: FunctionInfo | None = None
        expecting_param_list = False
        in_list_depth = 0

        i = 0
        while i < len(tokens):
            token = tokens[i]
            start_line = (token.map[0] + 1) if token.map else None
            end_line = token.map[1] if token.map else None

            if token.type == "heading_open":
                level = int(token.tag[1]) if token.tag.startswith("h") else 1
                inline_token = tokens[i + 1] if i + 1 < len(tokens) else None
                heading_text = inline_token.content.strip() if inline_token else ""

                if sections and sections[-1]["end_line"] is None and start_line is not None:
                    sections[-1]["end_line"] = start_line - 1

                headings.append(
                    {"level": level, "text": heading_text, "line": start_line, "file": file_path}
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

                # Check if heading documents a function signature
                heading_match = self.HEADING_FUNC_PATTERN.match(heading_text)
                if heading_match:
                    func_name = heading_match.group(1)
                    raw_params = heading_match.group(2)
                    active_func = FunctionInfo(
                        name=func_name,
                        signature=f"{func_name}({raw_params.strip()})",
                        parameters=self._parse_signature_params(raw_params, start_line or 0),
                        returns_doc=None,
                        file=file_path,
                        line=start_line,
                        section=current_section,
                        pattern="heading_signature",
                    )
                    documented_functions.append(active_func)
                else:
                    bare_match = self.HEADING_BARE_IDENT_PATTERN.match(heading_text)
                    if bare_match:
                        has_def, open_tick, func_name, close_tick = bare_match.groups()
                        is_backticked = bool(open_tick and close_tick)
                        if func_name.lower() not in self.NON_FUNCTION_HEADINGS:
                            is_snake_or_lower = "_" in func_name or func_name.islower()
                            under_func_parent = (
                                level >= 3 and parent_section in self.FUNCTION_SECTION_PARENTS
                            )
                            candidate = FunctionInfo(
                                name=func_name,
                                signature=f"{func_name}()",
                                parameters=[],
                                returns_doc=None,
                                file=file_path,
                                line=start_line,
                                section=current_section,
                                pattern="heading_name",
                            )
                            if has_def or is_backticked or is_snake_or_lower or under_func_parent:
                                active_func = candidate
                                documented_functions.append(active_func)
                            else:
                                pending_heading_candidate = candidate

                i += 3  # skip heading_open, inline, heading_close
                continue

            if token.type == "paragraph_open" and in_list_depth == 0:
                inline_token = tokens[i + 1] if i + 1 < len(tokens) else None
                para_text = inline_token.content.strip() if inline_token else ""

                if self.PARAM_SECTION_HEADER_PATTERN.match(para_text):
                    expecting_param_list = True
                    if active_func is None and pending_heading_candidate is not None:
                        active_func = pending_heading_candidate
                        documented_functions.append(active_func)
                        pending_heading_candidate = None
                else:
                    expecting_param_list = False

                    returns_match = self.RETURNS_LINE_PATTERN.match(para_text)
                    if returns_match:
                        if active_func is None and pending_heading_candidate is not None:
                            active_func = pending_heading_candidate
                            documented_functions.append(active_func)
                            pending_heading_candidate = None
                        if active_func is not None:
                            active_func.returns_doc = {
                                "text": returns_match.group(1).strip(),
                                "line": start_line,
                            }
                        i += 1
                        continue

                    labeled_match = self.LABELED_FUNC_PATTERN.match(para_text)
                    if labeled_match:
                        func_name = labeled_match.group(1)
                        raw_params = labeled_match.group(2) or ""
                        active_func = FunctionInfo(
                            name=func_name,
                            signature=f"{func_name}({raw_params.strip()})",
                            parameters=self._parse_signature_params(raw_params, start_line or 0),
                            returns_doc=None,
                            file=file_path,
                            line=start_line,
                            section=current_section,
                            pattern="labeled_function",
                        )
                        documented_functions.append(active_func)
                    else:
                        for match in self.INLINE_CODE_FUNC_PATTERN.finditer(para_text):
                            func_name = match.group(1)
                            raw_params = match.group(2)
                            func_entry = FunctionInfo(
                                name=func_name,
                                signature=f"{func_name}({raw_params.strip()})",
                                parameters=self._parse_signature_params(raw_params, start_line or 0),
                                returns_doc=None,
                                file=file_path,
                                line=start_line,
                                section=current_section,
                                pattern="inline_code_signature",
                            )
                            documented_functions.append(func_entry)
                            active_func = func_entry

            if token.type in ("bullet_list_open", "ordered_list_open"):
                in_list_depth += 1
            elif token.type in ("bullet_list_close", "ordered_list_close"):
                in_list_depth = max(0, in_list_depth - 1)
                if in_list_depth == 0:
                    expecting_param_list = False

            if token.type == "list_item_open" and expecting_param_list and active_func is not None:
                j = i + 1
                while j < len(tokens) and tokens[j].type != "list_item_close":
                    if tokens[j].type == "inline":
                        item_line = (tokens[j].map[0] + 1) if tokens[j].map else start_line
                        param = self._extract_param_from_list_item(tokens[j].content, item_line or 0)
                        if param:
                            active_func.parameters = self._merge_parameters(
                                active_func.parameters, [param]
                            )
                        break
                    j += 1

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

        # Convert to legacy format for consistency checker
        legacy_functions = []
        for f in documented_functions:
            legacy_functions.append({
                "name": f.name,
                "signature": f.signature,
                "parameters": [{"name": p.name, "line": p.line, "source": p.annotation or "signature"} for p in f.parameters],
                "returns_doc": f.returns_doc,
                "file": f.file,
                "line": f.line,
                "section": f.section,
                "pattern": getattr(f, "pattern", "unknown"),
            })

        return AnalysisResult(
            file=file_path,
            status="ok",
            error=None,
            module_docstring=None,
            functions=[self._to_function_info(f) for f in legacy_functions],
            classes=[],
            language=self.language_name,
            code_examples=code_examples,
        )

    def _to_function_info(self, doc_fn: dict[str, Any]) -> FunctionInfo:
        """Convert documented function dict to FunctionInfo."""
        return FunctionInfo(
            name=doc_fn["name"],
            signature=doc_fn.get("signature"),
            parameters=[
                Parameter(name=p["name"], line=p.get("line"), annotation=p.get("source"))
                for p in doc_fn.get("parameters", [])
            ],
            returns_doc=doc_fn.get("returns_doc"),
            file=doc_fn.get("file"),
            line=doc_fn.get("line"),
            section=doc_fn.get("section"),
            pattern=doc_fn.get("pattern"),
        )

    def _parse_signature_params(self, raw_params: str, line: int) -> list[Parameter]:
        """Extract parameter names from a comma-separated function signature string."""
        if not raw_params or not raw_params.strip():
            return []

        params: list[Parameter] = []
        for chunk in raw_params.split(","):
            token = chunk.strip()
            if not token or token in ("/", "*"):
                continue
            token = token.split("=", 1)[0].strip()
            token = token.split(":", 1)[0].strip()
            token = token.lstrip("*")
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", token):
                params.append(Parameter(name=token, line=line, annotation="signature"))
        return params

    def _extract_param_from_list_item(self, item_text: str, line: int) -> Parameter | None:
        """Extract a parameter name from a Markdown list item."""
        first_line = item_text.strip().splitlines()[0].strip() if item_text.strip() else ""
        match = self.PARAM_ITEM_PATTERN.match(first_line)
        if not match:
            return None
        return Parameter(name=match.group(1), line=line, annotation="parameter_list")

    def _merge_parameters(
        self, existing: list[Parameter], new_params: list[Parameter]
    ) -> list[Parameter]:
        """Merge parameter lists without duplicating names."""
        seen = {p.name for p in existing}
        merged = list(existing)
        for param in new_params:
            if param.name not in seen:
                seen.add(param.name)
                merged.append(param)
        return merged

    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Read a Markdown file from disk and analyze it."""
        display_path = (
            os.path.relpath(file_path, base_dir).replace("\\", "/")
            if base_dir
            else file_path
        )

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
        except (UnicodeDecodeError, OSError) as exc:
            return AnalysisResult(
                file=display_path,
                status="read_error",
                error={"message": str(exc)},
                language=self.language_name,
            )

        result = self.analyze_source(content, file_path=display_path)
        result.file = display_path
        return result


def create_analyzer() -> MarkdownAnalyzer:
    """Create a Markdown analyzer instance."""
    return MarkdownAnalyzer()


# Backward compatibility functions
def analyze_markdown_source(source_text: str, file_path: str = "<memory>") -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = MarkdownAnalyzer()
    result = analyzer.analyze_source(source_text, file_path)
    return _result_to_legacy_dict(result)


def analyze_markdown_file(file_path: str, base_dir: str | None = None) -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = MarkdownAnalyzer()
    result = analyzer.analyze_file(file_path, base_dir)
    return _result_to_legacy_dict(result)


def analyze_markdown_project(
    project_dir: str, markdown_files: list[str] | None = None
) -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = MarkdownAnalyzer()
    result = analyzer.analyze_project(project_dir, markdown_files)
    return _project_result_to_legacy_dict(result)


def _result_to_legacy_dict(result: AnalysisResult) -> dict[str, Any]:
    """Convert AnalysisResult to legacy dictionary format."""
    return {
        "file": result.file,
        "status": result.status,
        "error": result.error,
        "headings": [],  # Not extracted in new format
        "sections": [],
        "documented_functions": [
            {
                "name": f.name,
                "signature": getattr(f, "signature", f"{f.name}()"),
                "parameters": [{"name": p.name, "line": p.line, "source": p.annotation} for p in f.parameters],
                "returns_doc": getattr(f, "returns_doc", None),
                "file": getattr(f, "file", result.file),
                "line": getattr(f, "line", f.line),
                "section": getattr(f, "section", None),
                "pattern": getattr(f, "pattern", "unknown"),
            }
            for f in result.functions
        ],
        "code_examples": getattr(result, "code_examples", []),
    }


def _project_result_to_legacy_dict(result) -> dict[str, Any]:
    """Convert ProjectAnalysisResult to legacy dictionary format."""
    return {
        "summary": result.summary,
        "files": [_result_to_legacy_dict(f) for f in result.files],
    }