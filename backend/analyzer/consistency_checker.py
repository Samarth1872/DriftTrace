"""
Multi-language consistency checker for DriftTrace.
Compares code symbols from multiple languages against Markdown documentation.
"""

import difflib
import re
from typing import Any

from backend.services.scoring_service import calculate_freshness_score, classify_issue_severity

EXPLICIT_DOC_PATTERNS = {"heading_signature", "heading_name", "labeled_function"}
NONE_RETURN_HINTS = {"none", "nothing", "void", "n/a", "no return value"}


def _get_attr(obj: Any, attr: str, default: Any = None) -> Any:
    """Safely get attribute from either dataclass or dict."""
    if hasattr(obj, attr):
        return getattr(obj, attr)
    if isinstance(obj, dict):
        return obj.get(attr, default)
    return default

# Language-specific parameter extractors
LANGUAGE_PARAM_EXTRACTORS = {
    "Python": lambda fn: _get_python_effective_params(fn),
    "Java": lambda fn: _get_java_effective_params(fn),
    "C": lambda fn: _get_c_effective_params(fn),
    "C++": lambda fn: _get_cpp_effective_params(fn),
    "JavaScript": lambda fn: _get_js_effective_params(fn),
}

LANGUAGE_SIGNATURE_FORMATTERS = {
    "Python": lambda fn: _format_python_signature(fn),
    "Java": lambda fn: _format_java_signature(fn),
    "C": lambda fn: _format_c_signature(fn),
    "C++": lambda fn: _format_cpp_signature(fn),
    "JavaScript": lambda fn: _format_js_signature(fn),
}


def _build_issue(
    *,
    rule_id: str,
    title: str,
    description: str,
    source_file: str | None,
    doc_file: str | None,
    function_name: str | None,
    source_evidence: str,
    doc_evidence: str,
    source_language: str | None = None,
) -> dict[str, Any]:
    """Create a standardized consistency issue dictionary with rule-based severity."""
    return {
        "rule_id": rule_id,
        "title": title,
        "description": description,
        "source_file": source_file,
        "doc_file": doc_file,
        "function_name": function_name,
        "source_evidence": source_evidence,
        "doc_evidence": doc_evidence,
        "severity": classify_issue_severity(rule_id),
        "source_language": source_language,
    }


def _collect_code_symbols(code_reports: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """
    Index all functions and class methods from all language reports by name.

    Args:
        code_reports: Dict mapping language names to their ProjectAnalysisResult or legacy dict

    Returns:
        Dictionary mapping function names to list of {file, func, class_name, language}
    """
    symbols: dict[str, list[dict[str, Any]]] = {}

    for language, report in code_reports.items():
        if language == "Markdown":
            continue

        # Handle both new ProjectAnalysisResult objects and legacy dicts
        # Also handle legacy format where report is a dict with "files" key directly
        if hasattr(report, "files"):
            files = report.files
        elif isinstance(report, dict) and "files" in report:
            files = report["files"]
        elif isinstance(report, dict):
            # Legacy format: report is a dict with "files" key at top level
            # But the test wrapper creates {"files": [...]} so this is the files list
            files = report.get("files", [])
        else:
            files = []

        for file_entry in files:
            status = _get_attr(file_entry, "status")
            if status != "ok":
                continue

            file_path = _get_attr(file_entry, "file")

            # Get functions
            functions = _get_attr(file_entry, "functions", [])
            for fn in functions:
                fn_name = _get_attr(fn, "name")
                symbols.setdefault(fn_name, []).append(
                    {"file": file_path, "func": fn, "class_name": None, "language": language}
                )

            # Get classes and methods
            classes = _get_attr(file_entry, "classes", [])
            for cls in classes:
                cls_name = _get_attr(cls, "name")
                methods = _get_attr(cls, "methods", [])
                for method in methods:
                    method_name = _get_attr(method, "name")
                    symbols.setdefault(method_name, []).append(
                        {"file": file_path, "func": method, "class_name": cls_name, "language": language}
                    )

    return symbols


def _get_effective_params(func_info: Any, language: str) -> list[dict[str, Any]]:
    """Get effective parameters for a function, excluding implicit self/this."""
    extractor = LANGUAGE_PARAM_EXTRACTORS.get(language, lambda fn: [])
    return extractor(func_info)


def _format_signature(func_info: Any, language: str) -> str:
    """Format a function signature for evidence display."""
    formatter = LANGUAGE_SIGNATURE_FORMATTERS.get(language, lambda fn: fn.name)
    return formatter(func_info)


# =============================================================================
# Language-specific parameter extractors
# =============================================================================

def _get_python_effective_params(func_info: Any) -> list[dict[str, Any]]:
    """Return Python parameters excluding implicit 'self'/'cls' on methods."""
    params = _get_attr(func_info, "parameters", [])

    # Handle legacy dict format: {"positional": [...], "keyword_only": [...], "vararg": ..., "kwarg": ...}
    if isinstance(params, dict):
        positional = params.get("positional", [])
        keyword_only = params.get("keyword_only", [])
    else:
        # New flat list format (Parameter objects or dicts)
        positional = [p for p in params if _get_attr(p, "kind") in ("positional_only", "positional_or_keyword")]
        keyword_only = [p for p in params if _get_attr(p, "kind") == "keyword_only"]

    if _get_attr(func_info, "is_method") and positional:
        first_name = _get_attr(positional[0], "name")
        if first_name in ("self", "cls"):
            positional = positional[1:]

    def to_dict(p):
        if hasattr(p, "name"):
            return {
                "name": p.name,
                "kind": p.kind,
                "has_default": p.has_default,
                "default": p.default,
                "annotation": p.annotation,
            }
        return p

    return [to_dict(p) for p in positional + keyword_only]


def _get_java_effective_params(func_info: Any) -> list[dict[str, Any]]:
    """Return Java parameters (no implicit self in static methods)."""
    params = _get_attr(func_info, "parameters", [])

    # Java doesn't have implicit self in the same way, but instance methods have 'this'
    # We'll include all parameters for now
    def to_dict(p):
        if hasattr(p, "name"):
            return {
                "name": p.name,
                "kind": p.kind,
                "has_default": False,  # Java doesn't have default parameters
                "default": None,
                "annotation": p.annotation,
            }
        return p

    return [to_dict(p) for p in params]


def _get_c_effective_params(func_info: Any) -> list[dict[str, Any]]:
    """Return C parameters."""
    params = _get_attr(func_info, "parameters", [])

    def to_dict(p):
        if hasattr(p, "name"):
            return {
                "name": p.name,
                "kind": p.kind,
                "has_default": False,
                "default": None,
                "annotation": p.annotation,
            }
        return p

    return [to_dict(p) for p in params]


def _get_cpp_effective_params(func_info: Any) -> list[dict[str, Any]]:
    """Return C++ parameters."""
    return _get_c_effective_params(func_info)  # Same as C for now


def _get_js_effective_params(func_info: Any) -> list[dict[str, Any]]:
    """Return JavaScript parameters."""
    params = _get_attr(func_info, "parameters", [])

    def to_dict(p):
        if hasattr(p, "name"):
            return {
                "name": p.name,
                "kind": p.kind,
                "has_default": p.has_default,
                "default": p.default,
                "annotation": p.annotation,
            }
        return p

    return [to_dict(p) for p in params]


# =============================================================================
# Language-specific signature formatters
# =============================================================================

def _format_python_signature(func_info: Any) -> str:
    params = _get_python_effective_params(func_info)
    parts = []
    for p in params:
        if p.get("has_default"):
            parts.append(f"{p['name']}={p.get('default')}")
        else:
            parts.append(p["name"])
    name = _get_attr(func_info, "name")
    return f"def {name}({', '.join(parts)})"


def _format_java_signature(func_info: Any) -> str:
    params = _get_java_effective_params(func_info)
    parts = []
    for p in params:
        annotation = f"{p.get('annotation', '')} " if p.get("annotation") else ""
        parts.append(f"{annotation}{p['name']}")
    name = _get_attr(func_info, "name")
    return_type = _get_attr(func_info, "return_annotation")
    ret = f": {return_type}" if return_type else ""
    return f"{name}({', '.join(parts)}){ret}"


def _format_c_signature(func_info: Any) -> str:
    params = _get_c_effective_params(func_info)
    parts = []
    for p in params:
        annotation = f"{p.get('annotation', '')} " if p.get("annotation") else ""
        parts.append(f"{annotation}{p['name']}")
    name = _get_attr(func_info, "name")
    return_type = _get_attr(func_info, "return_annotation")
    ret = f" -> {return_type}" if return_type else ""
    return f"{name}({', '.join(parts)}){ret}"


def _format_cpp_signature(func_info: Any) -> str:
    return _format_c_signature(func_info)


def _format_js_signature(func_info: Any) -> str:
    params = _get_js_effective_params(func_info)
    parts = []
    for p in params:
        annotation = f": {p.get('annotation')}" if p.get("annotation") else ""
        default = f" = {p.get('default')}" if p.get("has_default") and p.get("default") else ""
        parts.append(f"{p['name']}{annotation}{default}")
    name = _get_attr(func_info, "name")
    return_type = _get_attr(func_info, "return_annotation")
    ret = f": {return_type}" if return_type else ""
    is_async = "async " if _get_attr(func_info, "is_async") else ""
    return f"{is_async}{name}({', '.join(parts)}){ret}"


# =============================================================================
# Consistency checks
# =============================================================================

def _is_plausible_rename(doc_name: str, code_name: str) -> bool:
    """Ensure snake_case names aren't matched solely on a shared suffix like '_student'."""
    doc_parts = doc_name.split("_")
    code_parts = code_name.split("_")
    if len(doc_parts) > 1 and len(doc_parts) == len(code_parts):
        diffs = [(a, b) for a, b in zip(doc_parts, code_parts) if a != b]
        if len(diffs) == 1:
            a, b = diffs[0]
            if difflib.SequenceMatcher(None, a, b).ratio() < 0.65:
                return False
    return True


def _find_reliable_close_match(name: str, candidates: list[str]) -> str | None:
    """Return a single unambiguous close match for an outdated function name, or None."""
    if not candidates:
        return None
    matches = [
        m
        for m in difflib.get_close_matches(name, candidates, n=2, cutoff=0.72)
        if _is_plausible_rename(name, m)
    ]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    score_1 = difflib.SequenceMatcher(None, name, matches[0]).ratio()
    score_2 = difflib.SequenceMatcher(None, name, matches[1]).ratio()
    if score_1 - score_2 >= 0.08:
        return matches[0]
    return None


def check_undocumented_functions(
    code_symbols: dict[str, list[dict[str, Any]]],
    documented_names: set[str],
    searched_md_files: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Check 1: Detect public functions/methods missing from Markdown docs."""
    issues: list[dict[str, Any]] = []
    md_files = searched_md_files or []
    if md_files:
        doc_file_label = ", ".join(md_files)
        doc_evidence = f"Not documented in searched Markdown file(s): {doc_file_label}"
    else:
        doc_file_label = "No Markdown files found"
        doc_evidence = "No Markdown files found in the uploaded project."

    for name, entries in code_symbols.items():
        if name.startswith("_") or name in documented_names:
            continue

        for entry in entries:
            fn = entry["func"]
            language = entry.get("language", "Unknown")
            display_name = (
                f"{entry['class_name']}.{name}" if entry["class_name"] else name
            )
            issues.append(
                _build_issue(
                    rule_id="undocumented_function",
                    title="Undocumented Function",
                    description=f"Public function '{display_name}' ({language}) is defined in source code but not documented in any Markdown file.",
                    source_file=entry["file"],
                    doc_file=doc_file_label,
                    function_name=name,
                    source_evidence=f"Line {getattr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                    doc_evidence=doc_evidence,
                    source_language=language,
                )
            )

    return issues


def check_documented_functions(
    doc_functions: list[dict[str, Any]],
    code_symbols: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Checks 2 & 5: Detect missing functions and outdated function names."""
    issues: list[dict[str, Any]] = []
    candidate_names = list(code_symbols.keys())

    for doc_fn in doc_functions:
        name = doc_fn["name"]
        if name in code_symbols:
            continue

        close_match = _find_reliable_close_match(name, candidate_names)
        if close_match and len(code_symbols[close_match]) == 1:
            target = code_symbols[close_match][0]
            target_fn = target["func"]
            language = _get_attr(target, "language", "Unknown")
            issues.append(
                _build_issue(
                    rule_id="outdated_function_name",
                    title="Outdated Function Name",
                    description=(
                        f"Documentation references '{name}()', which closely matches "
                        f"'{close_match}()' in the source code ({language}) and may be outdated."
                    ),
                    source_file=target["file"],
                    doc_file=doc_fn["file"],
                    function_name=name,
                    source_evidence=f"Line {_get_attr(target_fn, 'line', 0)}: {_format_signature(target_fn, language)}",
                    doc_evidence=f"Line {doc_fn['line']}: {doc_fn['signature']}",
                    source_language=language,
                )
            )
        elif _get_attr(doc_fn, "pattern") in EXPLICIT_DOC_PATTERNS:
            issues.append(
                _build_issue(
                    rule_id="documented_function_not_found",
                    title="Documented Function Not Found",
                    description=(
                        f"Function '{name}()' is documented in '{doc_fn['file']}' "
                        "but could not be found in any scanned source file."
                    ),
                    source_file=None,
                    doc_file=doc_fn["file"],
                    function_name=name,
                    source_evidence="No matching function or method definition found in any supported language.",
                    doc_evidence=f"Line {doc_fn['line']}: {doc_fn['signature']}",
                )
            )

    return issues


def check_parameters(
    doc_fn: dict[str, Any],
    code_entry: dict[str, Any],
) -> list[dict[str, Any]]:
    """Checks 3 & 4: Detect parameter mismatches and missing documented parameters."""
    issues: list[dict[str, Any]] = []
    fn = code_entry["func"]
    language = _get_attr(code_entry, "language", "Unknown")
    source_file = code_entry["file"]

    code_params = _get_effective_params(fn, language)
    code_param_map = {p["name"]: p for p in code_params}

    doc_params = _get_attr(doc_fn, "parameters", [])
    doc_param_names = {p["name"] for p in doc_params}

    # Check 3: Documented parameters that do not exist in code
    for dp in doc_params:
        if dp["name"] not in code_param_map:
            issues.append(
                _build_issue(
                    rule_id="parameter_mismatch",
                    title="Function Parameter Mismatch",
                    description=(
                        f"Documentation for '{_get_attr(fn, 'name')}()' "
                        f"lists parameter '{dp['name']}', which does not exist in the "
                        f"{language} function signature."
                    ),
                    source_file=source_file,
                    doc_file=doc_fn["file"],
                    function_name=_get_attr(fn, "name"),
                    source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                    doc_evidence=f"Line {_get_attr(dp, 'line', 0)}: Parameter '{dp['name']}'",
                    source_language=language,
                )
            )

    # Check 4: Code parameters missing from documentation
    for cp in code_params:
        if cp["name"] not in doc_param_names:
            is_required = not cp.get("has_default", False)
            issues.append(
                _build_issue(
                    rule_id="missing_required_parameter" if is_required else "missing_optional_parameter",
                    title="Missing Documented Parameter",
                    description=(
                        f"Parameter '{cp['name']}' of '{_get_attr(fn, 'name')}()' "
                        f"is present in {language} source code but missing from '{doc_fn['file']}'."
                    ),
                    source_file=source_file,
                    doc_file=doc_fn["file"],
                    function_name=_get_attr(fn, "name"),
                    source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                    doc_evidence=f"Line {doc_fn['line']}: {doc_fn['signature']} (missing '{cp['name']}')",
                    source_language=language,
                )
            )

    return issues


def check_return_information(
    doc_fn: dict[str, Any],
    code_entry: dict[str, Any],
) -> list[dict[str, Any]]:
    """Check 6: Detect missing or changed return information when reliably documented."""
    returns_doc = _get_attr(doc_fn, "returns_doc")
    if not returns_doc:
        return []

    fn = code_entry["func"]
    language = _get_attr(code_entry, "language", "Unknown")

    doc_text = returns_doc["text"].strip()
    doc_lower = re.sub(r"[`*_.]", "", doc_text).strip().lower()
    doc_says_none = any(
        doc_lower == hint or doc_lower.startswith(f"{hint} ")
        for hint in NONE_RETURN_HINTS
    )

    # Get return statements from code
    code_returns = _get_attr(fn, "returns", [])

    def _get_return_value(r):
        if isinstance(r, dict):
            return r.get("value")
        return getattr(r, "value", None)

    def _get_return_line(r):
        if isinstance(r, dict):
            return r.get("line")
        return getattr(r, "line", 0)

    non_none_returns = [
        r for r in code_returns
        if _get_return_value(r) not in (None, "None")
    ]

    if doc_says_none and non_none_returns:
        first_ret = non_none_returns[0]
        ret_line = _get_return_line(first_ret)
        ret_value = _get_return_value(first_ret) or ""
        return [
            _build_issue(
                rule_id="changed_return_info",
                title="Changed Return Information",
                description=(
                    f"Documentation for '{_get_attr(fn, 'name')}()' "
                    f"states it returns nothing/None, but the {language} implementation returns a value."
                ),
                source_file=code_entry["file"],
                doc_file=doc_fn["file"],
                function_name=_get_attr(fn, "name"),
                source_evidence=f"Line {ret_line}: return {ret_value}",
                doc_evidence=f"Line {returns_doc['line']}: Returns: {doc_text}",
                source_language=language,
            )
        ]

    if not doc_says_none and not non_none_returns:
        return [
            _build_issue(
                rule_id="changed_return_info",
                title="Missing or Changed Return Information",
                description=(
                    f"Documentation for '{_get_attr(fn, 'name')}()' "
                    f"describes a return value ('{doc_text}'), but the {language} function "
                    "has no non-None return statement."
                ),
                source_file=code_entry["file"],
                doc_file=doc_fn["file"],
                function_name=_get_attr(fn, "name"),
                source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)} (returns None implicitly/explicitly)",
                doc_evidence=f"Line {returns_doc['line']}: Returns: {doc_text}",
                source_language=language,
            )
        ]

    return []


def check_code_examples(
    markdown_report: Any,
    code_symbols: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """
    Check 7: Validate code examples against unambiguous top-level functions.
    Currently only validates Python code examples.
    """
    import ast

    issues: list[dict[str, Any]] = []

    # Handle both new and legacy markdown report formats
    md_files = _get_attr(markdown_report, "files", [])

    for md_file in md_files:
        status = _get_attr(md_file, "status")
        if status != "ok":
            continue

        code_examples = _get_attr(md_file, "code_examples", [])

        for example in code_examples:
            lang = (example.get("language") or "").lower()
            if lang not in ("python", "py", ""):
                continue

            try:
                tree = ast.parse(example["code"])
            except SyntaxError:
                continue

            base_line = (example.get("line") or 1) - 1
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue

                func_name = node.func.id
                entries = code_symbols.get(func_name, [])
                if len(entries) != 1 or entries[0]["class_name"] is not None:
                    continue

                if any(isinstance(a, ast.Starred) for a in node.args) or any(
                    kw.arg is None for kw in node.keywords
                ):
                    continue

                entry = entries[0]
                fn = entry["func"]
                language = _get_attr(entry, "language", "Python")

                if language != "Python":
                    continue  # Only validate Python examples for now

                # Use language-specific parameter extractor to handle both legacy and new formats
                code_params = _get_effective_params(fn, language)
                code_param_map = {p["name"]: p for p in code_params}

                # Convert to the format expected by the validation logic
                positional = [p for p in code_params if p.get("kind") in ("positional_only", "positional_or_keyword")]
                keyword_only = [p for p in code_params if p.get("kind") == "keyword_only"]
                has_vararg = any(p.get("kind") == "vararg" for p in code_params)
                has_kwarg = any(p.get("kind") == "kwarg" for p in code_params)

                all_param_names = {p["name"] for p in positional + keyword_only}
                required_pos_names = {
                    p["name"]
                    for p in positional if not p.get("has_default", False)
                }
                required_kw_names = {
                    p["name"]
                    for p in keyword_only if not p.get("has_default", False)
                }

                call_kw_names = {kw.arg for kw in node.keywords if kw.arg is not None}
                call_line = base_line + getattr(node, "lineno", 1)
                call_src = ast.unparse(node)

                # Unknown keyword argument
                if not has_kwarg:
                    unknown_kws = sorted(call_kw_names - all_param_names)
                    if unknown_kws:
                        issues.append(
                            _build_issue(
                                rule_id="outdated_code_example",
                                title="Outdated Code Example",
                                description=(
                                    f"Code example calls '{func_name}()' with unknown keyword "
                                    f"argument(s): {', '.join(unknown_kws)}."
                                ),
                                source_file=entry["file"],
                                doc_file=_get_attr(md_file, "file"),
                                function_name=func_name,
                                source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                                doc_evidence=f"Line {call_line}: {call_src}",
                                source_language=language,
                            )
                        )
                        continue

                # Too many positional arguments
                if not has_vararg and len(node.args) > len(positional):
                    issues.append(
                        _build_issue(
                            rule_id="outdated_code_example",
                            title="Outdated Code Example",
                            description=(
                                f"Code example passes {len(node.args)} positional argument(s) to "
                                f"'{func_name}()', which accepts at most {len(positional)}."
                            ),
                            source_file=entry["file"],
                            doc_file=_get_attr(md_file, "file"),
                            function_name=func_name,
                            source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                            doc_evidence=f"Line {call_line}: {call_src}",
                            source_language=language,
                        )
                    )
                    continue

                # Missing required positional or keyword-only arguments
                supplied_pos_names = {
                    _get_attr(positional[idx], "name")
                    for idx in range(min(len(node.args), len(positional)))
                }
                missing_required = sorted(
                    (required_pos_names | required_kw_names)
                    - supplied_pos_names
                    - call_kw_names
                )
                if missing_required:
                    issues.append(
                        _build_issue(
                            rule_id="outdated_code_example",
                            title="Outdated Code Example",
                            description=(
                                f"Code example for '{func_name}()' omits required argument(s): "
                                f"{', '.join(missing_required)}."
                            ),
                            source_file=entry["file"],
                            doc_file=_get_attr(md_file, "file"),
                            function_name=func_name,
                            source_evidence=f"Line {_get_attr(fn, 'line', 0)}: {_format_signature(fn, language)}",
                            doc_evidence=f"Line {call_line}: {call_src}",
                            source_language=language,
                        )
                    )

    return issues


def _normalize_doc_function(doc_fn: Any) -> dict[str, Any]:
    """Convert a documented function (FunctionInfo or dict) to a consistent dict format."""
    if isinstance(doc_fn, dict):
        return doc_fn
    # FunctionInfo object - convert to dict
    return {
        "name": _get_attr(doc_fn, "name"),
        "signature": _get_attr(doc_fn, "signature"),
        "parameters": [{"name": _get_attr(p, "name"), "line": _get_attr(p, "line"), "source": _get_attr(p, "annotation")} for p in _get_attr(doc_fn, "parameters", [])],
        "returns_doc": _get_attr(doc_fn, "returns_doc"),
        "file": _get_attr(doc_fn, "file"),
        "line": _get_attr(doc_fn, "line"),
        "section": _get_attr(doc_fn, "section"),
        "pattern": _get_attr(doc_fn, "pattern"),
    }


def run_consistency_checks(
    code_reports: dict[str, Any],
    markdown_report: Any,
) -> dict[str, Any]:
    """
    Compare code analysis reports from multiple languages against Markdown documentation.

    Args:
        code_reports: Dict mapping language names to ProjectAnalysisResult or legacy dict
        markdown_report: Markdown ProjectAnalysisResult or legacy dict

    Returns:
        Consistency report with issues and freshness score
    """
    code_symbols = _collect_code_symbols(code_reports)

    doc_functions: list[dict[str, Any]] = []
    searched_md_files: list[str] = []

    md_files = _get_attr(markdown_report, "files", [])
    for md_file in md_files:
        file_attr = _get_attr(md_file, "file")
        if file_attr:
            searched_md_files.append(file_attr)
        status = _get_attr(md_file, "status")
        if status == "ok":
            doc_funcs = _get_attr(md_file, "functions", _get_attr(md_file, "documented_functions", []))
            # Normalize to dict format
            doc_functions.extend(_normalize_doc_function(df) for df in doc_funcs)

    documented_names = {df["name"] for df in doc_functions}

    issues: list[dict[str, Any]] = []
    issues.extend(check_undocumented_functions(code_symbols, documented_names, searched_md_files))
    issues.extend(check_documented_functions(doc_functions, code_symbols))

    for doc_fn in doc_functions:
        entries = code_symbols.get(doc_fn["name"], [])
        # Only run parameter & return checks on explicit doc definitions with an unambiguous code match
        if len(entries) == 1 and doc_fn.get("pattern") in EXPLICIT_DOC_PATTERNS:
            issues.extend(check_parameters(doc_fn, entries[0]))
            issues.extend(check_return_information(doc_fn, entries[0]))

    issues.extend(check_code_examples(markdown_report, code_symbols))

    # Deduplicate identical issues while preserving detection order
    seen_keys: set[tuple[Any, ...]] = set()
    unique_issues: list[dict[str, Any]] = []
    for issue in issues:
        key = (
            issue["rule_id"],
            issue["function_name"],
            issue["source_file"],
            issue["doc_file"],
            issue["source_evidence"],
            issue["doc_evidence"],
        )
        if key not in seen_keys:
            seen_keys.add(key)
            unique_issues.append(issue)
    issues = unique_issues

    total_code_funcs = sum(len(v) for k, v in code_symbols.items() if not k.startswith("_"))
    has_detectable_docs = any(
        _get_attr(md_file, "status") == "ok"
        and (
            _get_attr(md_file, "functions", _get_attr(md_file, "documented_functions"))
            or _get_attr(md_file, "code_examples")
        )
        for md_file in md_files
    )

    freshness = calculate_freshness_score(
        issues,
        has_detectable_docs=has_detectable_docs,
        code_functions_count=total_code_funcs,
        documented_functions_count=len(doc_functions),
    )

    return {
        "summary": {
            "total_issues": freshness["counts"]["total"],
            "high_severity": freshness["counts"]["high"],
            "medium_severity": freshness["counts"]["medium"],
            "low_severity": freshness["counts"]["low"],
            "freshness_score": freshness["score"],
            "freshness_percentage": freshness["percentage"],
            "freshness_status": freshness["status"],
            "freshness_details": freshness,
        },
        "issues": issues,
    }