"""
Python analyzer using the built-in ast module.
"""

import ast
import os
from typing import Any

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
)


class PythonAnalyzer(BaseAnalyzer):
    """Analyzer for Python source files using AST."""

    language_name = "Python"
    file_extensions = [".py"]

    def _unparse_or_none(self, node: ast.AST | None) -> str | None:
        """Convert an AST expression node back to source text, or return None."""
        if node is None:
            return None
        return ast.unparse(node)

    def _extract_parameters(self, args_node: ast.arguments) -> list[Parameter]:
        """Extract positional, keyword-only, vararg, kwarg, and default parameter values."""
        all_positional = list(args_node.posonlyargs) + list(args_node.args)
        defaults = list(args_node.defaults)
        first_default_idx = len(all_positional) - len(defaults)
        posonly_count = len(args_node.posonlyargs)

        params: list[Parameter] = []

        for idx, arg in enumerate(all_positional):
            has_default = idx >= first_default_idx
            default_node = defaults[idx - first_default_idx] if has_default else None
            params.append(
                Parameter(
                    name=arg.arg,
                    kind="positional_only" if idx < posonly_count else "positional_or_keyword",
                    has_default=has_default,
                    default=self._unparse_or_none(default_node),
                    annotation=self._unparse_or_none(arg.annotation),
                )
            )

        for arg, default_node in zip(args_node.kwonlyargs, args_node.kw_defaults):
            has_default = default_node is not None
            params.append(
                Parameter(
                    name=arg.arg,
                    kind="keyword_only",
                    has_default=has_default,
                    default=self._unparse_or_none(default_node),
                    annotation=self._unparse_or_none(arg.annotation),
                )
            )

        if args_node.vararg:
            params.append(
                Parameter(
                    name=args_node.vararg.arg,
                    kind="vararg",
                    annotation=self._unparse_or_none(args_node.vararg.annotation),
                )
            )

        if args_node.kwarg:
            params.append(
                Parameter(
                    name=args_node.kwarg.arg,
                    kind="kwarg",
                    annotation=self._unparse_or_none(args_node.kwarg.annotation),
                )
            )

        return params

    def _extract_return_statements(
        self, func_node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> list[dict[str, Any]]:
        """Extract return statements belonging directly to func_node (excluding nested scopes)."""
        returns: list[dict[str, Any]] = []

        def _visit(statements: list[ast.stmt]) -> None:
            for stmt in statements:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(stmt, ast.Return):
                    returns.append(
                        {
                            "line": stmt.lineno,
                            "value": self._unparse_or_none(stmt.value),
                        }
                    )
                else:
                    for child in ast.iter_child_nodes(stmt):
                        if isinstance(child, ast.stmt):
                            _visit([child])

        _visit(func_node.body)
        return returns

    def _extract_function_info(
        self, func_node: ast.FunctionDef | ast.AsyncFunctionDef, is_method: bool = False
    ) -> FunctionInfo:
        """Extract structured metadata from a FunctionDef or AsyncFunctionDef node."""
        return FunctionInfo(
            name=func_node.name,
            is_async=isinstance(func_node, ast.AsyncFunctionDef),
            is_method=is_method,
            line=func_node.lineno,
            end_line=func_node.end_lineno,
            docstring=ast.get_docstring(func_node),
            parameters=self._extract_parameters(func_node.args),
            return_annotation=self._unparse_or_none(func_node.returns),
            returns=self._extract_return_statements(func_node),
        )

    def _extract_class_info(self, class_node: ast.ClassDef) -> ClassInfo:
        """Extract structured metadata and methods from a ClassDef node."""
        methods = [
            self._extract_function_info(item, is_method=True)
            for item in class_node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]

        return ClassInfo(
            name=class_node.name,
            line=class_node.lineno,
            end_line=class_node.end_lineno,
            docstring=ast.get_docstring(class_node),
            bases=[ast.unparse(base) for base in class_node.bases],
            methods=methods,
        )

    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse Python source code with ast.parse and extract metadata."""
        try:
            tree = ast.parse(source_code, filename=file_path)
        except SyntaxError as exc:
            return AnalysisResult(
                file=file_path,
                status="syntax_error",
                error={
                    "message": exc.msg,
                    "line": exc.lineno,
                    "offset": exc.offset,
                },
                module_docstring=None,
                language=self.language_name,
            )

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(self._extract_function_info(node, is_method=False))
            elif isinstance(node, ast.ClassDef):
                classes.append(self._extract_class_info(node))

        return AnalysisResult(
            file=file_path,
            status="ok",
            error=None,
            module_docstring=ast.get_docstring(tree),
            functions=functions,
            classes=classes,
            language=self.language_name,
        )

    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Read a Python file from disk and analyze it."""
        display_path = (
            os.path.relpath(file_path, base_dir).replace("\\", "/")
            if base_dir
            else file_path
        )

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                source_code = f.read()
        except (UnicodeDecodeError, OSError) as exc:
            return AnalysisResult(
                file=display_path,
                status="read_error",
                error={"message": str(exc)},
                language=self.language_name,
            )

        if not source_code.strip():
            return AnalysisResult(
                file=display_path,
                status="empty",
                error={"message": "File is empty"},
                language=self.language_name,
            )

        result = self.analyze_source(source_code, file_path=display_path)
        result.file = display_path
        return result


# Backward compatibility functions
def analyze_python_source(source_code: str, file_path: str = "<memory>") -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = PythonAnalyzer()
    result = analyzer.analyze_source(source_code, file_path)
    return _result_to_legacy_dict(result)


def analyze_python_file(file_path: str, base_dir: str | None = None) -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = PythonAnalyzer()
    result = analyzer.analyze_file(file_path, base_dir)
    return _result_to_legacy_dict(result)


def analyze_python_project(
    project_dir: str, python_files: list[str] | None = None
) -> dict[str, Any]:
    """Legacy function for backward compatibility."""
    analyzer = PythonAnalyzer()
    result = analyzer.analyze_project(project_dir, python_files)
    return _project_result_to_legacy_dict(result)


def _result_to_legacy_dict(result: AnalysisResult) -> dict[str, Any]:
    """Convert AnalysisResult to legacy dictionary format."""
    return {
        "file": result.file,
        "status": result.status,
        "error": result.error,
        "module_docstring": result.module_docstring,
        "functions": [_function_to_legacy_dict(f) for f in result.functions],
        "classes": [_class_to_legacy_dict(c) for c in result.classes],
    }


def _function_to_legacy_dict(func: FunctionInfo) -> dict[str, Any]:
    """Convert FunctionInfo to legacy dictionary format."""
    positional = [p for p in func.parameters if p.kind in ("positional_only", "positional_or_keyword")]
    keyword_only = [p for p in func.parameters if p.kind == "keyword_only"]
    vararg = next((p.name for p in func.parameters if p.kind == "vararg"), None)
    kwarg = next((p.name for p in func.parameters if p.kind == "kwarg"), None)

    return {
        "name": func.name,
        "is_async": func.is_async,
        "is_method": func.is_method,
        "line": func.line,
        "end_line": func.end_line,
        "docstring": func.docstring,
        "parameters": {
            "positional": [
                {
                    "name": p.name,
                    "kind": p.kind,
                    "has_default": p.has_default,
                    "default": p.default,
                    "annotation": p.annotation,
                }
                for p in positional
            ],
            "keyword_only": [
                {
                    "name": p.name,
                    "kind": p.kind,
                    "has_default": p.has_default,
                    "default": p.default,
                    "annotation": p.annotation,
                }
                for p in keyword_only
            ],
            "vararg": vararg,
            "kwarg": kwarg,
        },
        "return_annotation": func.return_annotation,
        "returns": func.returns,
    }


def _class_to_legacy_dict(cls: ClassInfo) -> dict[str, Any]:
    """Convert ClassInfo to legacy dictionary format."""
    return {
        "name": cls.name,
        "line": cls.line,
        "end_line": cls.end_line,
        "docstring": cls.docstring,
        "bases": cls.bases,
        "methods": [_function_to_legacy_dict(m) for m in cls.methods],
    }


def _project_result_to_legacy_dict(result) -> dict[str, Any]:
    """Convert ProjectAnalysisResult to legacy dictionary format."""
    return {
        "summary": result.summary,
        "files": [_result_to_legacy_dict(f) for f in result.files],
    }