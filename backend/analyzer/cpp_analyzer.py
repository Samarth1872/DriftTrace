"""
C++ analyzer using pycparser with C++ extensions or tree-sitter.
Requires: pip install pycparser
Optional: pip install tree-sitter tree-sitter-cpp
"""

import os
import re
from typing import Any

try:
    from pycparser import c_parser, c_ast
    PYCPARSER_AVAILABLE = True
except ImportError:
    PYCPARSER_AVAILABLE = False
    c_parser = None
    c_ast = None

try:
    from tree_sitter import Language, Parser
    import tree_sitter_cpp as tscpp
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
)


class CppAnalyzer(BaseAnalyzer):
    """Analyzer for C++ source files."""

    language_name = "C++"
    file_extensions = [".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"]

    def __init__(self):
        self._parser = None
        self._use_tree_sitter = False

        if TREE_SITTER_AVAILABLE:
            try:
                self._cpp_language = Language(tscpp.language())
                self._parser = Parser(self._cpp_language)
                self._use_tree_sitter = True
            except Exception:
                pass

        if not self._use_tree_sitter and PYCPARSER_AVAILABLE:
            self._pycparser = c_parser.CParser()
        elif not self._use_tree_sitter:
            raise RuntimeError(
                "C++ analyzer requires either 'pycparser' or 'tree-sitter' with 'tree-sitter-cpp'. "
                "Install with: pip install pycparser  OR  pip install tree-sitter tree-sitter-cpp"
            )

    def _extract_parameters_ts(self, node, source_bytes: bytes) -> list[Parameter]:
        """Extract parameters using tree-sitter."""
        params: list[Parameter] = []

        def get_text(n):
            return source_bytes[n.start_byte:n.end_byte].decode("utf-8", errors="replace")

        # Find parameter_list node
        for child in node.children:
            if child.type == "parameter_list":
                for param in child.children:
                    if param.type == "parameter_declaration":
                        param_name = None
                        param_type = None
                        for pchild in param.children:
                            if pchild.type in ("identifier", "reference_declarator", "pointer_declarator"):
                                if pchild.type == "identifier":
                                    param_name = get_text(pchild)
                                else:
                                    # Handle reference/pointer
                                    for gc in pchild.children:
                                        if gc.type == "identifier":
                                            param_name = get_text(gc)
                                            break
                            elif pchild.type not in (",", "(", ")"):
                                param_type = get_text(pchild)

                        if param_name:
                            params.append(
                                Parameter(
                                    name=param_name,
                                    kind="positional_or_keyword",
                                    annotation=param_type,
                                )
                            )
        return params

    def _extract_return_type_ts(self, node, source_bytes: bytes) -> str | None:
        """Extract return type using tree-sitter."""
        for child in node.children:
            if child.type in ("primitive_type", "type_identifier", "template_type", "qualified_identifier"):
                return source_bytes[child.start_byte:child.end_byte].decode("utf-8", errors="replace")
        return None

    def _extract_function_info_ts(self, node, source_bytes: bytes, class_name: str | None = None) -> FunctionInfo:
        """Extract function info using tree-sitter."""
        def get_text(n):
            return source_bytes[n.start_byte:n.end_byte].decode("utf-8", errors="replace")

        name = None
        is_method = class_name is not None
        is_static = False
        is_virtual = False
        is_const = False

        for child in node.children:
            if child.type in ("identifier", "field_identifier", "destructor_name", "constructor_name"):
                name = get_text(child)
                # Remove ~ from destructor name
                if name.startswith("~"):
                    name = name[1:]
            elif child.type in ("storage_class_specifier", "function_specifier"):
                text = get_text(child)
                if text == "static":
                    is_static = True
                elif text == "virtual":
                    is_virtual = True
            elif child.type == "const":
                is_const = True

        if not name and class_name:
            # Could be constructor/destructor
            for child in node.children:
                if child.type in ("type_identifier", "field_identifier"):
                    name = get_text(child)
                    break

        if not name:
            name = "unknown"

        params = self._extract_parameters_ts(node, source_bytes)
        return_type = self._extract_return_type_ts(node, source_bytes)

        line = node.start_point[0] + 1

        return FunctionInfo(
            name=name,
            is_async=False,
            is_method=is_method,
            line=line,
            end_line=node.end_point[0] + 1 if node.end_point else None,
            docstring=None,
            parameters=params,
            return_annotation=return_type,
            returns=[],
            class_name=class_name,
        )

    def _extract_class_info_ts(self, node, source_bytes: bytes) -> ClassInfo:
        """Extract class/struct info using tree-sitter."""
        def get_text(n):
            return source_bytes[n.start_byte:n.end_byte].decode("utf-8", errors="replace")

        name = None
        bases = []
        methods: list[FunctionInfo] = []

        for child in node.children:
            if child.type == "type_identifier":
                name = get_text(child)
            elif child.type == "base_class_clause":
                for base in child.children:
                    if base.type == "type_identifier":
                        bases.append(get_text(base))
            elif child.type == "field_declaration_list":
                for member in child.children:
                    if member.type in ("function_declaration", "function_definition", "declaration"):
                        methods.append(self._extract_function_info_ts(member, source_bytes, name))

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

    def _analyze_with_tree_sitter(self, source_code: str, file_path: str) -> AnalysisResult:
        """Analyze using tree-sitter."""
        source_bytes = source_code.encode("utf-8")
        tree = self._parser.parse(source_bytes)

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        def traverse(node):
            if node.type == "function_definition":
                # Top-level function
                for child in node.children:
                    if child.type == "function_declarator":
                        functions.append(self._extract_function_info_ts(child, source_bytes))
            elif node.type in ("class_specifier", "struct_specifier"):
                classes.append(self._extract_class_info_ts(node, source_bytes))
            elif node.type == "declaration":
                # Could be function declaration
                for child in node.children:
                    if child.type == "function_declarator":
                        functions.append(self._extract_function_info_ts(child, source_bytes))

            for child in node.children:
                traverse(child)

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

    def _analyze_with_pycparser(self, source_code: str, file_path: str) -> AnalysisResult:
        """Analyze using pycparser (limited C++ support)."""
        # Preprocess to remove C++ specific keywords that pycparser can't handle
        # This is a fallback and won't handle templates, classes, etc. well
        processed_code = self._preprocess_cpp_for_pycparser(source_code)

        try:
            ast = self._pycparser.parse(processed_code, filename=file_path)
        except Exception as exc:
            return AnalysisResult(
                file=file_path,
                status="syntax_error",
                error={"message": f"Parse error: {str(exc)}"},
                language=self.language_name,
            )

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        for node in ast.ext:
            if isinstance(node, c_ast.FuncDef):
                if node.decl:
                    func_info = self._extract_function_info_pycparser(node.decl)
                    if func_info:
                        functions.append(func_info)
            elif isinstance(node, c_ast.Decl):
                if isinstance(node.type, c_ast.FuncDecl):
                    func_info = self._extract_function_info_pycparser(node)
                    if func_info:
                        functions.append(func_info)

        return AnalysisResult(
            file=file_path,
            status="ok",
            error=None,
            module_docstring=None,
            functions=functions,
            classes=classes,
            language=self.language_name,
        )

    def _preprocess_cpp_for_pycparser(self, code: str) -> str:
        """Preprocess C++ code to make it parseable by pycparser."""
        # Remove C++ keywords that pycparser doesn't understand
        # This is a minimal fallback - won't handle templates, classes, etc.
        replacements = [
            (r"\bnamespace\b", ""),
            (r"\busing\b", ""),
            (r"\bclass\b", "struct"),  # Treat class as struct
            (r"\bpublic:", ""),
            (r"\bprivate:", ""),
            (r"\bprotected:", ""),
            (r"\bvirtual\b", ""),
            (r"\boverride\b", ""),
            (r"\bfinal\b", ""),
            (r"\bconstexpr\b", "const"),
            (r"\bnoexcept\b", ""),
            (r"\bnullptr\b", "NULL"),
            (r"\btemplate\s*<[^>]*>", ""),  # Remove template declarations
            (r"::", "_"),  # Scope resolution
        ]
        result = code
        for pattern, repl in replacements:
            result = re.sub(pattern, repl, result)
        return result

    def _extract_function_info_pycparser(self, decl) -> FunctionInfo | None:
        """Extract function info using pycparser."""
        func_decl = decl.type
        if not isinstance(func_decl, c_ast.FuncDecl):
            return None

        # Extract parameters
        params: list[Parameter] = []
        if func_decl.args:
            for param in func_decl.args.params:
                if isinstance(param, c_ast.Decl):
                    param_name = param.name or "unnamed"
                    param_type = self._extract_type_string_pycparser(param.type) if param.type else None
                    params.append(Parameter(name=param_name, kind="positional_or_keyword", annotation=param_type))

        return FunctionInfo(
            name=decl.name,
            is_async=False,
            is_method=False,
            line=decl.coord.line if decl.coord else 0,
            end_line=None,
            docstring=None,
            parameters=params,
            return_annotation=self._extract_type_string_pycparser(func_decl.type.type) if func_decl.type else None,
            returns=[],
        )

    def _extract_type_string_pycparser(self, type_node) -> str | None:
        """Extract type as string from pycparser type node."""
        if type_node is None:
            return None
        if isinstance(type_node, c_ast.TypeDecl):
            if type_node.type:
                return self._extract_type_string_pycparser(type_node.type)
            return type_node.declname
        elif isinstance(type_node, c_ast.IdentifierType):
            return " ".join(type_node.names)
        elif isinstance(type_node, c_ast.PtrDecl):
            base = self._extract_type_string_pycparser(type_node.type)
            return f"{base}*" if base else "void*"
        elif isinstance(type_node, c_ast.ArrayDecl):
            base = self._extract_type_string_pycparser(type_node.type)
            return f"{base}[]"
        return type_node.__class__.__name__

    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse C++ source code and extract metadata."""
        if not source_code.strip():
            return AnalysisResult(
                file=file_path,
                status="empty",
                error={"message": "File is empty"},
                language=self.language_name,
            )

        if self._use_tree_sitter:
            return self._analyze_with_tree_sitter(source_code, file_path)
        else:
            return self._analyze_with_pycparser(source_code, file_path)

    def analyze_file(self, file_path: str, base_dir: str | None = None) -> AnalysisResult:
        """Read a C++ file from disk and analyze it."""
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


def create_analyzer() -> CppAnalyzer:
    """Create a C++ analyzer instance."""
    return CppAnalyzer()


def is_available() -> bool:
    """Check if C++ analyzer is available."""
    return TREE_SITTER_AVAILABLE or PYCPARSER_AVAILABLE