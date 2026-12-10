import ast
import os
from typing import Any

from backend.utils.file_handler import discover_supported_files


def _unparse_or_none(node: ast.AST | None) -> str | None:
    """Convert an AST expression node back to source text, or return None."""
    if node is None:
        return None
    return ast.unparse(node)


def extract_parameters(args_node: ast.arguments) -> dict[str, Any]:
    """Extract positional, keyword-only, vararg, kwarg, and default parameter values."""
    all_positional = list(args_node.posonlyargs) + list(args_node.args)
    defaults = list(args_node.defaults)
    # In Python's AST, defaults align to the rightmost positional parameters.
    first_default_idx = len(all_positional) - len(defaults)
    posonly_count = len(args_node.posonlyargs)

    positional_params: list[dict[str, Any]] = []
    for idx, arg in enumerate(all_positional):
        has_default = idx >= first_default_idx
        default_node = defaults[idx - first_default_idx] if has_default else None
        positional_params.append(
            {
                "name": arg.arg,
                "kind": "positional_only" if idx < posonly_count else "positional_or_keyword",
                "has_default": has_default,
                "default": _unparse_or_none(default_node),
                "annotation": _unparse_or_none(arg.annotation),
            }
        )

    keyword_only_params: list[dict[str, Any]] = []
    for arg, default_node in zip(args_node.kwonlyargs, args_node.kw_defaults):
        has_default = default_node is not None
        keyword_only_params.append(
            {
                "name": arg.arg,
                "kind": "keyword_only",
                "has_default": has_default,
                "default": _unparse_or_none(default_node),
                "annotation": _unparse_or_none(arg.annotation),
            }
        )

    return {
        "positional": positional_params,
        "keyword_only": keyword_only_params,
        "vararg": args_node.vararg.arg if args_node.vararg else None,
        "kwarg": args_node.kwarg.arg if args_node.kwarg else None,
    }


def extract_return_statements(
    func_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[dict[str, Any]]:
    """Extract return statements belonging directly to func_node (excluding nested scopes)."""
    returns: list[dict[str, Any]] = []

    def _visit(statements: list[ast.stmt]) -> None:
        for stmt in statements:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # Do not descend into nested functions or classes.
                continue
            if isinstance(stmt, ast.Return):
                returns.append(
                    {
                        "line": stmt.lineno,
                        "value": _unparse_or_none(stmt.value),
                    }
                )
            else:
                for child in ast.iter_child_nodes(stmt):
                    if isinstance(child, ast.stmt):
                        _visit([child])

    _visit(func_node.body)
    return returns


def extract_function_info(
    func_node: ast.FunctionDef | ast.AsyncFunctionDef,
    is_method: bool = False,
) -> dict[str, Any]:
    """Extract structured metadata from a FunctionDef or AsyncFunctionDef node."""
    return {
        "name": func_node.name,
        "is_async": isinstance(func_node, ast.AsyncFunctionDef),
        "is_method": is_method,
        "line": func_node.lineno,
        "end_line": func_node.end_lineno,
        "docstring": ast.get_docstring(func_node),
        "parameters": extract_parameters(func_node.args),
        "return_annotation": _unparse_or_none(func_node.returns),
        "returns": extract_return_statements(func_node),
    }


def extract_class_info(class_node: ast.ClassDef) -> dict[str, Any]:
    """Extract structured metadata and methods from a ClassDef node."""
    methods = [
        extract_function_info(item, is_method=True)
        for item in class_node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]

    return {
        "name": class_node.name,
        "line": class_node.lineno,
        "end_line": class_node.end_lineno,
        "docstring": ast.get_docstring(class_node),
        "bases": [ast.unparse(base) for base in class_node.bases],
        "methods": methods,
    }


def analyze_python_source(source_code: str, file_path: str = "<memory>") -> dict[str, Any]:
    """Parse Python source code with ast.parse (never executing it) and extract metadata."""
    try:
        tree = ast.parse(source_code, filename=file_path)
    except SyntaxError as exc:
        return {
            "file": file_path,
            "status": "syntax_error",
            "error": {
                "message": exc.msg,
                "line": exc.lineno,
                "offset": exc.offset,
            },
            "module_docstring": None,
            "functions": [],
            "classes": [],
        }

    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(extract_function_info(node, is_method=False))
        elif isinstance(node, ast.ClassDef):
            classes.append(extract_class_info(node))

    return {
        "file": file_path,
        "status": "ok",
        "error": None,
        "module_docstring": ast.get_docstring(tree),
        "functions": functions,
        "classes": classes,
    }


def analyze_python_file(file_path: str, base_dir: str | None = None) -> dict[str, Any]:
    """Read a Python file from disk and analyze it without executing it."""
    display_path = (
        os.path.relpath(file_path, base_dir).replace("\\", "/")
        if base_dir
        else file_path
    )

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            source_code = f.read()
    except (UnicodeDecodeError, OSError) as exc:
        return {
            "file": display_path,
            "status": "read_error",
            "error": {"message": str(exc)},
            "module_docstring": None,
            "functions": [],
            "classes": [],
        }

    return analyze_python_source(source_code, file_path=display_path)


def analyze_python_project(
    project_dir: str,
    python_files: list[str] | None = None,
) -> dict[str, Any]:
    """Analyze all Python files in an extracted project directory."""
    if python_files is None:
        python_files, _ = discover_supported_files(project_dir)

    file_results: list[dict[str, Any]] = []
    total_functions = 0
    total_classes = 0
    total_methods = 0
    error_count = 0

    for rel_path in python_files:
        full_path = os.path.join(project_dir, rel_path)
        result = analyze_python_file(full_path, base_dir=project_dir)
        file_results.append(result)

        if result["status"] != "ok":
            error_count += 1
        else:
            total_functions += len(result["functions"])
            total_classes += len(result["classes"])
            total_methods += sum(len(cls["methods"]) for cls in result["classes"])

    return {
        "summary": {
            "files_scanned": len(python_files),
            "files_with_errors": error_count,
            "total_functions": total_functions,
            "total_classes": total_classes,
            "total_methods": total_methods,
        },
        "files": file_results,
    }
