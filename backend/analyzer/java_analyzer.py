"""
Java analyzer using javalang parser.
Requires: pip install javalang
"""

import os
from typing import Any

try:
    import javalang
    JAVA_PARSER_AVAILABLE = True
except ImportError:
    JAVA_PARSER_AVAILABLE = False
    javalang = None

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
)


class JavaAnalyzer(BaseAnalyzer):
    """Analyzer for Java source files using javalang."""

    language_name = "Java"
    file_extensions = [".java"]

    def __init__(self):
        if not JAVA_PARSER_AVAILABLE:
            raise RuntimeError(
                "Java analyzer requires 'javalang' package. "
                "Install it with: pip install javalang"
            )

    def _extract_modifiers(self, modifiers: set[str]) -> dict[str, bool]:
        """Extract relevant modifiers."""
        return {
            "is_public": "public" in modifiers,
            "is_private": "private" in modifiers,
            "is_protected": "protected" in modifiers,
            "is_static": "static" in modifiers,
            "is_final": "final" in modifiers,
            "is_abstract": "abstract" in modifiers,
            "is_synchronized": "synchronized" in modifiers,
            "is_native": "native" in modifiers,
            "is_strictfp": "strictfp" in modifiers,
        }

    def _extract_parameters(self, parameters: list) -> list[Parameter]:
        """Extract parameters from javalang FormalParameter list."""
        params: list[Parameter] = []
        for param in parameters:
            # javalang FormalParameter has: name, type, varargs, annotations, modifiers
            param_name = param.name
            param_type = str(param.type) if param.type else None
            is_varargs = getattr(param, "varargs", False)

            params.append(
                Parameter(
                    name=param_name,
                    kind="vararg" if is_varargs else "positional_or_keyword",
                    annotation=param_type,
                )
            )
        return params

    def _extract_return_type(self, return_type) -> str | None:
        """Extract return type from javalang Type."""
        if return_type is None:
            return None
        return str(return_type)

    def _extract_method_info(self, method_decl, class_name: str | None = None) -> FunctionInfo:
        """Extract method information from a MethodDeclaration."""
        modifiers = self._extract_modifiers(set(method_decl.modifiers))

        return FunctionInfo(
            name=method_decl.name,
            is_async=False,  # Java doesn't have async methods in the same way
            is_method=True,
            line=method_decl.position.line if method_decl.position else 0,
            end_line=None,  # javalang doesn't provide end line
            docstring=self._extract_javadoc(method_decl),
            parameters=self._extract_parameters(method_decl.parameters),
            return_annotation=self._extract_return_type(method_decl.return_type),
            returns=[],  # Would need body analysis
            class_name=class_name,
        )

    def _extract_constructor_info(self, constructor_decl, class_name: str) -> FunctionInfo:
        """Extract constructor information from a ConstructorDeclaration."""
        modifiers = self._extract_modifiers(set(constructor_decl.modifiers))

        return FunctionInfo(
            name=class_name,  # Constructor name is class name
            is_async=False,
            is_method=True,
            line=constructor_decl.position.line if constructor_decl.position else 0,
            end_line=None,
            docstring=self._extract_javadoc(constructor_decl),
            parameters=self._extract_parameters(constructor_decl.parameters),
            return_annotation=None,  # Constructors don't have return type
            returns=[],
            class_name=class_name,
        )

    def _extract_javadoc(self, node) -> str | None:
        """Extract Javadoc comment from a node."""
        # javalang stores documentation in the 'documentation' attribute
        doc = getattr(node, "documentation", None)
        if doc:
            # Clean up Javadoc formatting
            lines = doc.split("\n")
            cleaned = []
            for line in lines:
                line = line.strip()
                if line.startswith("*"):
                    line = line[1:].strip()
                if line and not line.startswith("@"):
                    cleaned.append(line)
            return " ".join(cleaned) if cleaned else None
        return None

    def _extract_class_info(self, class_decl, file_path: str) -> ClassInfo:
        """Extract class information from a ClassDeclaration."""
        modifiers = self._extract_modifiers(set(class_decl.modifiers))

        methods: list[FunctionInfo] = []

        # Extract methods
        for member in class_decl.body:
            if isinstance(member, javalang.tree.MethodDeclaration):
                methods.append(self._extract_method_info(member, class_decl.name))
            elif isinstance(member, javalang.tree.ConstructorDeclaration):
                methods.append(self._extract_constructor_info(member, class_decl.name))

        # Extract base classes (extends)
        bases = []
        if class_decl.extends:
            for ext in class_decl.extends:
                bases.append(str(ext))

        # Extract interfaces (implements)
        if class_decl.implements:
            for impl in class_decl.implements:
                bases.append(f"implements {impl}")

        return ClassInfo(
            name=class_decl.name,
            line=class_decl.position.line if class_decl.position else 0,
            end_line=None,
            docstring=self._extract_javadoc(class_decl),
            bases=bases,
            methods=methods,
        )

    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse Java source code with javalang and extract metadata."""
        if not source_code.strip():
            return AnalysisResult(
                file=file_path,
                status="empty",
                error={"message": "File is empty"},
                language=self.language_name,
            )

        try:
            tree = javalang.parse.parse(source_code)
        except javalang.parser.JavaSyntaxError as exc:
            return AnalysisResult(
                file=file_path,
                status="syntax_error",
                error={
                    "message": str(exc),
                    "line": getattr(exc, "line", None),
                    "column": getattr(exc, "column", None),
                },
                language=self.language_name,
            )
        except Exception as exc:
            return AnalysisResult(
                file=file_path,
                status="parser_error",
                error={"message": f"Parser error: {str(exc)}"},
                language=self.language_name,
            )

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        # javalang returns a CompilationUnit with types
        for path, node in tree:
            if isinstance(node, javalang.tree.ClassDeclaration):
                classes.append(self._extract_class_info(node, file_path))
            elif isinstance(node, javalang.tree.InterfaceDeclaration):
                # Treat interfaces as classes for consistency
                class_info = self._extract_interface_info(node, file_path)
                classes.append(class_info)
            elif isinstance(node, javalang.tree.MethodDeclaration):
                # Top-level method (not in a class) - rare in Java but possible in scripts
                functions.append(self._extract_method_info(node))
            elif isinstance(node, javalang.tree.FieldDeclaration):
                # Fields - could be extracted if needed
                pass

        return AnalysisResult(
            file=file_path,
            status="ok",
            error=None,
            module_docstring=None,  # Java doesn't have module-level docstrings
            functions=functions,
            classes=classes,
            language=self.language_name,
        )

    def _extract_interface_info(self, interface_decl, file_path: str) -> ClassInfo:
        """Extract interface information."""
        methods: list[FunctionInfo] = []

        for member in interface_decl.body:
            if isinstance(member, javalang.tree.MethodDeclaration):
                methods.append(self._extract_method_info(member, interface_decl.name))
            elif isinstance(member, javalang.tree.ConstantDeclaration):
                # Interface constants - could be handled if needed
                pass

        bases = []
        if interface_decl.extends:
            for ext in interface_decl.extends:
                bases.append(f"extends {ext}")

        return ClassInfo(
            name=interface_decl.name,
            line=interface_decl.position.line if interface_decl.position else 0,
            end_line=None,
            docstring=self._extract_javadoc(interface_decl),
            bases=bases,
            methods=methods,
        )

    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Read a Java file from disk and analyze it."""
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

        result = self.analyze_source(source_code, file_path=display_path)
        result.file = display_path
        return result


# Factory function for dynamic loading
def create_analyzer() -> JavaAnalyzer:
    """Create a Java analyzer instance."""
    return JavaAnalyzer()


# Backward compatibility check
def is_available() -> bool:
    """Check if Java analyzer is available."""
    return JAVA_PARSER_AVAILABLE