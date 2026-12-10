"""
Base analyzer interface and common data structures for multi-language support.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Parameter:
    """Represents a function/method parameter."""
    name: str
    kind: str = "positional_or_keyword"  # positional_only, positional_or_keyword, keyword_only, vararg, kwarg
    has_default: bool = False
    default: str | None = None
    annotation: str | None = None
    line: int | None = None


@dataclass
class FunctionInfo:
    """Represents a function or method."""
    name: str
    is_async: bool = False
    is_method: bool = False
    line: int = 0
    end_line: int | None = None
    docstring: str | None = None
    parameters: list[Parameter] = field(default_factory=list)
    return_annotation: str | None = None
    returns: list[dict[str, Any]] = field(default_factory=list)  # list of {"line": int, "value": str}
    class_name: str | None = None  # parent class if method
    # Documentation-specific fields
    signature: str | None = None  # Full signature string for documented functions
    returns_doc: dict[str, Any] | None = None  # Documented return info
    file: str | None = None  # Source file for documented functions
    section: str | None = None  # Documentation section
    pattern: str | None = None  # Pattern used to detect this function


@dataclass
class ClassInfo:
    """Represents a class."""
    name: str
    line: int = 0
    end_line: int | None = None
    docstring: str | None = None
    bases: list[str] = field(default_factory=list)
    methods: list[FunctionInfo] = field(default_factory=list)


@dataclass
class AnalysisResult:
    """Result of analyzing a single source file."""
    file: str
    status: str  # "ok", "syntax_error", "read_error", "empty", "parser_error"
    error: dict[str, Any] | None = None
    module_docstring: str | None = None
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    language: str = ""
    code_examples: list[dict[str, Any]] = field(default_factory=list)  # For Markdown: list of {"language": str, "code": str, "line": int, "end_line": int, "file": str, "section": str}


@dataclass
class ProjectAnalysisResult:
    """Result of analyzing a project for a specific language."""
    language: str
    summary: dict[str, Any]
    files: list[AnalysisResult]


class BaseAnalyzer(ABC):
    """Abstract base class for language-specific analyzers."""

    # Class attributes to be overridden by subclasses
    language_name: str = ""
    file_extensions: list[str] = []

    @abstractmethod
    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Analyze source code from a string."""
        pass

    @abstractmethod
    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Analyze a source file from disk."""
        pass

    def analyze_project(self, project_dir: str, files: list[str] | None = None) -> ProjectAnalysisResult:
        """Analyze all files of this language in a project directory."""
        if files is None:
            files = self.discover_files(project_dir)

        file_results: list[AnalysisResult] = []
        total_functions = 0
        total_classes = 0
        total_methods = 0
        error_count = 0

        for rel_path in files:
            full_path = os.path.join(project_dir, rel_path)
            result = self.analyze_file(full_path, base_dir=project_dir)
            file_results.append(result)

            if result.status != "ok":
                error_count += 1
            else:
                total_functions += len(result.functions)
                total_classes += len(result.classes)
                total_methods += sum(len(cls.methods) for cls in result.classes)

        return ProjectAnalysisResult(
            language=self.language_name,
            summary={
                "files_scanned": len(files),
                "files_with_errors": error_count,
                "total_functions": total_functions,
                "total_classes": total_classes,
                "total_methods": total_methods,
            },
            files=file_results,
        )

    def discover_files(self, project_dir: str) -> list[str]:
        """Discover files matching this analyzer's extensions."""
        import os
        found: list[str] = []
        extensions = set(self.file_extensions)

        for root, dirs, filenames in os.walk(project_dir):
            # Skip ignored directories
            dirs[:] = [d for d in dirs if d not in {"__pycache__", ".git", "venv", ".venv", "node_modules"}]

            for fname in filenames:
                _, ext = os.path.splitext(fname.lower())
                if ext in extensions:
                    full_path = os.path.join(root, fname)
                    rel_path = os.path.relpath(full_path, project_dir).replace("\\", "/")
                    found.append(rel_path)

        return sorted(found)


# Import os at module level for discover_files
import os