"""
C analyzer using pycparser.
Requires: pip install pycparser
"""

import os
import tempfile
from typing import Any

try:
    from pycparser import c_parser, c_ast, parse_file
    C_PARSER_AVAILABLE = True
except ImportError:
    C_PARSER_AVAILABLE = False
    c_parser = None
    c_ast = None
    parse_file = None

from backend.analyzer.base_analyzer import (
    AnalysisResult,
    BaseAnalyzer,
    ClassInfo,
    FunctionInfo,
    Parameter,
)


class CAnalyzer(BaseAnalyzer):
    """Analyzer for C source files using pycparser."""

    language_name = "C"
    file_extensions = [".c", ".h"]

    def __init__(self):
        if not C_PARSER_AVAILABLE:
            raise RuntimeError(
                "C analyzer requires 'pycparser' package. "
                "Install it with: pip install pycparser"
            )
        self.parser = c_parser.CParser()

        # Fake libc includes for parsing without system headers
        # Only typedefs - no #define as pycparser doesn't support preprocessor directives
        self.fake_includes = r"""
typedef unsigned long size_t;
typedef long ssize_t;
typedef int ptrdiff_t;
typedef void* va_list;
typedef struct { int __val[2]; } __mbstate_t;
typedef long time_t;
typedef long clock_t;
typedef int wchar_t;
typedef struct { long long __val; } *FILE;
typedef struct { int __val[16]; } pthread_mutex_t;
typedef struct { int __val[16]; } pthread_cond_t;
"""

    def _get_node_location(self, node) -> int:
        """Extract line number from a node."""
        if hasattr(node, "coord") and node.coord:
            return node.coord.line
        return 0

    def _extract_type_string(self, type_node) -> str | None:
        """Extract type as string from a pycparser type node."""
        if type_node is None:
            return None

        # Handle different type node types
        if isinstance(type_node, c_ast.TypeDecl):
            # TypeDecl has a declname and type
            if type_node.type:
                return self._extract_type_string(type_node.type)
            return type_node.declname
        elif isinstance(type_node, c_ast.IdentifierType):
            return " ".join(type_node.names)
        elif isinstance(type_node, c_ast.PtrDecl):
            base = self._extract_type_string(type_node.type)
            return f"{base}*" if base else "void*"
        elif isinstance(type_node, c_ast.ArrayDecl):
            base = self._extract_type_string(type_node.type)
            return f"{base}[]"
        elif isinstance(type_node, c_ast.FuncDecl):
            return "function"
        elif isinstance(type_node, c_ast.Struct):
            name = type_node.name or "anonymous_struct"
            return f"struct {name}"
        elif isinstance(type_node, c_ast.Union):
            name = type_node.name or "anonymous_union"
            return f"union {name}"
        elif isinstance(type_node, c_ast.Enum):
            name = type_node.name or "anonymous_enum"
            return f"enum {name}"
        elif isinstance(type_node, c_ast.Typedef):
            return type_node.name
        else:
            return type_node.__class__.__name__

    def _extract_parameters(self, func_decl: c_ast.FuncDecl) -> list[Parameter]:
        """Extract parameters from a FuncDecl."""
        params: list[Parameter] = []

        if func_decl.args:
            for param in func_decl.args.params:
                if isinstance(param, c_ast.Decl):
                    param_name = param.name or "unnamed"
                    param_type = self._extract_type_string(param.type) if param.type else None
                    params.append(
                        Parameter(
                            name=param_name,
                            kind="positional_or_keyword",
                            annotation=param_type,
                        )
                    )

        return params

    def _extract_return_type(self, func_decl: c_ast.FuncDecl) -> str | None:
        """Extract return type from a FuncDecl."""
        if func_decl.type and isinstance(func_decl.type, c_ast.TypeDecl):
            return self._extract_type_string(func_decl.type.type)
        return None

    def _extract_function_info(self, decl: c_ast.Decl) -> FunctionInfo:
        """Extract function information from a Decl node."""
        func_decl = decl.type
        if not isinstance(func_decl, c_ast.FuncDecl):
            return None

        return FunctionInfo(
            name=decl.name,
            is_async=False,
            is_method=False,  # C doesn't have methods
            line=self._get_node_location(decl),
            end_line=None,
            docstring=None,  # C doesn't have standard docstrings
            parameters=self._extract_parameters(func_decl),
            return_annotation=self._extract_return_type(func_decl),
            returns=[],  # Would need body analysis
        )

    def _extract_struct_info(self, struct: c_ast.Struct, file_path: str) -> ClassInfo:
        """Extract struct information (treated as class for consistency)."""
        methods: list[FunctionInfo] = []

        if struct.decls:
            for member in struct.decls:
                if isinstance(member, c_ast.Decl):
                    # Could be a function pointer field
                    if isinstance(member.type, c_ast.FuncDecl):
                        # Function pointer - treat as method
                        func_info = self._extract_function_info(member)
                        if func_info:
                            func_info.is_method = True
                            func_info.class_name = struct.name or "anonymous_struct"
                            methods.append(func_info)

        return ClassInfo(
            name=struct.name or "anonymous_struct",
            line=self._get_node_location(struct),
            end_line=None,
            docstring=None,
            bases=[],
            methods=methods,
        )

    def _extract_typedef_info(self, typedef: c_ast.Typedef, file_path: str) -> ClassInfo | None:
        """Extract typedef information if it's a struct/union/enum."""
        if isinstance(typedef.type, c_ast.TypeDecl):
            type_decl = typedef.type
            if isinstance(type_decl.type, (c_ast.Struct, c_ast.Union, c_ast.Enum)):
                # This is a typedef for a struct/union/enum
                if isinstance(type_decl.type, c_ast.Struct):
                    return self._extract_struct_info(type_decl.type, file_path)
                # Could handle union/enum similarly
        return None

    def _preprocess_code(self, source_code: str) -> str:
        """Strip preprocessor directives and prepend fake includes for parsing."""
        lines = source_code.split('\n')
        # Remove preprocessor directives (lines starting with #)
        code_lines = [line for line in lines if not line.lstrip().startswith('#')]
        code_without_directives = '\n'.join(code_lines)
        return self.fake_includes + "\n" + code_without_directives

    def analyze_source(self, source_code: str, file_path: str = "<memory>") -> AnalysisResult:
        """Parse C source code with pycparser and extract metadata."""
        if not source_code.strip():
            return AnalysisResult(
                file=file_path,
                status="empty",
                error={"message": "File is empty"},
                language=self.language_name,
            )

        # Preprocess code to remove preprocessor directives
        processed_code = self._preprocess_code(source_code)

        try:
            ast = self.parser.parse(processed_code, filename=file_path)
        except Exception as exc:
            return AnalysisResult(
                file=file_path,
                status="syntax_error",
                error={"message": f"Parse error: {str(exc)}"},
                language=self.language_name,
            )

        functions: list[FunctionInfo] = []
        classes: list[ClassInfo] = []

        # Traverse the AST
        for node in ast.ext:
            if isinstance(node, c_ast.FuncDef):
                # Function definition
                if node.decl:
                    func_info = self._extract_function_info(node.decl)
                    if func_info:
                        functions.append(func_info)
            elif isinstance(node, c_ast.Decl):
                if isinstance(node.type, c_ast.FuncDecl):
                    # Function declaration (prototype)
                    func_info = self._extract_function_info(node)
                    if func_info:
                        functions.append(func_info)
                elif isinstance(node.type, c_ast.TypeDecl):
                    # Could be a typedef for struct/union/enum
                    typedef_info = self._extract_typedef_info(node, file_path)
                    if typedef_info:
                        classes.append(typedef_info)
            elif isinstance(node, (c_ast.Struct, c_ast.Union, c_ast.Enum)):
                # Struct/Union/Enum definition at file scope
                if isinstance(node, c_ast.Struct):
                    classes.append(self._extract_struct_info(node, file_path))
                # Could handle Union/Enum similarly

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
        """Read a C file from disk and analyze it."""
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


def create_analyzer() -> CAnalyzer:
    """Create a C analyzer instance."""
    return CAnalyzer()


def is_available() -> bool:
    """Check if C analyzer is available."""
    return C_PARSER_AVAILABLE