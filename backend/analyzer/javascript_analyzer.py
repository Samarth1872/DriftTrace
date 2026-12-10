"""
JavaScript/TypeScript analyzer using tree-sitter.
Requires: pip install tree-sitter tree-sitter-javascript
Optional: pip install tree-sitter-typescript (for TypeScript support)
"""

import os
from typing import Any

try:
    from tree_sitter import Language, Parser
    import tree_sitter_javascript as tsjs
    TREE_SITTER_JS_AVAILABLE = True
except ImportError:
    TREE_SITTER_JS_AVAILABLE = False

try:
    import tree_sitter_typescript as tsts
    TREE_SITTER_TS_AVAILABLE = True
except ImportError:
    TREE_SITTER_TS_AVAILABLE = False

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
)


class JavaScriptAnalyzer(BaseAnalyzer):
    """Analyzer for JavaScript/TypeScript source files using tree-sitter."""

    language_name = "JavaScript"
    file_extensions = [".js", ".jsx", ".mjs", ".cjs"]

    def __init__(self):
        if not TREE_SITTER_JS_AVAILABLE:
            raise RuntimeError(
                "JavaScript analyzer requires 'tree-sitter' and 'tree-sitter-javascript'. "
                "Install with: pip install tree-sitter tree-sitter-javascript"
            )

        self._js_language = Language(tsjs.language())
        self._parser = Parser(self._js_language)

        # Try to add TypeScript support
        self._ts_parser = None
        if TREE_SITTER_TS_AVAILABLE:
            try:
                self._ts_language = Language(tsts.language_typescript())
                self._ts_parser = Parser(self._ts_language)
            except Exception:
                pass

    def _get_text(self, node, source_bytes: bytes) -> str:
        """Extract text from a node."""
        return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

    def _extract_parameters(self, node, source_bytes: bytes) -> list[Parameter]:
        """Extract parameters from a formal_parameters node."""
        params: list[Parameter] = []

        for child in node.children:
            if child.type == "formal_parameter":
                param_name = None
                param_type = None
                has_default = False
                default_value = None

                for pchild in child.children:
                    if pchild.type == "identifier":
                        param_name = self._get_text(pchild, source_bytes)
                    elif pchild.type in ("type_annotation", "type"):
                        param_type = self._get_text(pchild, source_bytes)
                    elif pchild.type == "=":
                        has_default = True
                    elif pchild.type in ("expression", "assignment_pattern") and has_default:
                        default_value = self._get_text(pchild, source_bytes)
                    elif pchild.type == "rest_pattern":
                        # Handle rest parameters (...args)
                        for rc in pchild.children:
                            if rc.type == "identifier":
                                param_name = "..." + self._get_text(rc, source_bytes)

                if param_name:
                    params.append(
                        Parameter(
                            name=param_name,
                            kind="vararg" if param_name.startswith("...") else "positional_or_keyword",
                            has_default=has_default,
                            default=default_value,
                            annotation=param_type,
                        )
                    )

        return params

    def _extract_return_type(self, node, source_bytes: bytes) -> str | None:
        """Extract return type from a function node."""
        for child in node.children:
            if child.type == "type_annotation":
                return self._get_text(child, source_bytes)
        return None

    def _extract_function_info(
        self, node, source_bytes: bytes, class_name: str | None = None, is_method: bool = False
    ) -> FunctionInfo:
        """Extract function information."""
        name = None
        is_async = False
        is_generator = False

        for child in node.children:
            if child.type in ("identifier", "property_identifier", "private_property_identifier"):
                name = self._get_text(child, source_bytes)
            elif child.type == "async":
                is_async = True
            elif child.type == "*":
                is_generator = True

        if not name:
            # Could be anonymous function or method shorthand
            if is_method and class_name:
                name = f"<method in {class_name}>"
            else:
                name = "<anonymous>"

        params = []
        return_type = None

        for child in node.children:
            if child.type == "formal_parameters":
                params = self._extract_parameters(child, source_bytes)
            elif child.type == "type_annotation":
                return_type = self._extract_return_type(child, source_bytes)

        line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1 if node.end_point else None

        return FunctionInfo(
            name=name,
            is_async=is_async,
            is_method=is_method,
            line=line,
            end_line=end_line,
            docstring=self._extract_jsdoc(node, source_bytes),
            parameters=params,
            return_annotation=return_type,
            returns=[],  # Would need body analysis
            class_name=class_name,
        )

    def _extract_jsdoc(self, node, source_bytes: bytes) -> str | None:
        """Extract JSDoc comment preceding a node."""
        # tree-sitter doesn't include comments in the AST by default
        # We'd need to use the comment node type or parse comments separately
        # For now, return None - could be enhanced later
        return None

    def _extract_class_info(self, node, source_bytes: bytes) -> ClassInfo:
        """Extract class information."""
        name = None
        bases = []
        methods: list[FunctionInfo] = []

        for child in node.children:
            if child.type == "identifier":
                name = self._get_text(child, source_bytes)
            elif child.type == "class_heritage":
                for heritage_child in child.children:
                    if heritage_child.type == "extends_clause":
                        for ext in heritage_child.children:
                            if ext.type == "identifier":
                                bases.append(f"extends {self._get_text(ext, source_bytes)}")
            elif child.type == "class_body":
                for member in child.children:
                    if member.type == "method_definition":
                        methods.append(self._extract_function_info(member, source_bytes, name, is_method=True))
                    elif member.type == "field_definition":
                        # Could handle class fields
                        pass

        if not name:
            name = "anonymous_class"

        return ClassInfo(
            name=name,
            line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1 if node.end_point else None,
            docstring=None,
            bases=bases,
            methods=methods,
        )

    def _extract_arrow_function(self, node, source_bytes: bytes, class_name: str | None = None) -> FunctionInfo | None:
        """Extract arrow function assigned to a variable."""
        # Find the variable declarator parent
        parent = node.parent
        if parent and parent.type == "variable_declarator":
            for child in parent.children:
                if child.type == "identifier":
                    name = self._get_text(child, source_bytes)
                    params = []
                    for n in node.children:
                        if n.type == "formal_parameters":
                            params = self._extract_parameters(n, source_bytes)
                    return FunctionInfo(
                        name=name,
                        is_async=False,
                        is_method=False,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1 if node.end_point else None,
                        docstring=None,
                        parameters=params,
                        return_annotation=None,
                        returns=[],
                        class_name=class_name,
                    )
        return None

    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse JavaScript/TypeScript source code and extract metadata."""
        if not source_code.strip():
            return AnalysisResult(
                file=file_path,
                status="empty",
                error={"message": "File is empty"},
                language=self.language_name,
            )

        # Choose parser based on file extension
        is_typescript = file_path.endswith((".ts", ".tsx"))
        parser = self._ts_parser if (is_typescript and self._ts_parser) else self._parser

        if parser is None:
            return AnalysisResult(
                file=file_path,
                status="parser_error",
                error={"message": "No parser available for this file type"},
                language=self.language_name,
            )

        source_bytes = source_code.encode("utf-8")
        tree = parser.parse(source_bytes)

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        def traverse(node, current_class: str | None = None):
            if node.type in ("function_declaration", "function_expression"):
                func = self._extract_function_info(node, source_bytes, current_class, is_method=current_class is not None)
                if func:
                    functions.append(func)
            elif node.type == "arrow_function":
                func = self._extract_arrow_function(node, source_bytes, current_class)
                if func:
                    functions.append(func)
            elif node.type == "method_definition":
                func = self._extract_function_info(node, source_bytes, current_class, is_method=True)
                if func:
                    functions.append(func)
            elif node.type in ("class_declaration", "class_expression"):
                class_info = self._extract_class_info(node, source_bytes)
                if class_info:
                    classes.append(class_info)
                    # Traverse class body with class name
                    for child in node.children:
                        if child.type == "class_body":
                            traverse(child, class_info.name)
                            return
            elif node.type == "lexical_declaration" or node.type == "variable_declaration":
                # Handle const/let/var function assignments
                for child in node.children:
                    if child.type == "variable_declarator":
                        for gc in child.children:
                            if gc.type in ("function_expression", "arrow_function"):
                                func = self._extract_function_info(gc, source_bytes) if gc.type == "function_expression" else self._extract_arrow_function(gc, source_bytes)
                                if func:
                                    functions.append(func)

            for child in node.children:
                traverse(child, current_class)

        traverse(tree.root_node)

        return AnalysisResult(
            file=file_path,
            status="ok",
            error=None,
            module_docstring=None,
            functions=functions,
            classes=classes,
            language=self.language_name,
        )

    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Read a JavaScript/TypeScript file from disk and analyze it."""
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


def create_analyzer() -> JavaScriptAnalyzer:
    """Create a JavaScript analyzer instance."""
    return JavaScriptAnalyzer()


def is_available() -> bool:
    """Check if JavaScript analyzer is available."""
    return TREE_SITTER_JS_AVAILABLE