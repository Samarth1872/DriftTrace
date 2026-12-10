import os
import tempfile
import unittest

from backend.analyzer.code_analyzer import (
    analyze_python_project,
    analyze_python_source,
)


class TestPythonAnalyzer(unittest.TestCase):
    def test_simple_function_with_docstring_and_return(self):
        code = '''
def greet(name: str) -> str:
    """Return a greeting message."""
    return f"Hello, {name}"
'''
        result = analyze_python_source(code, "greet.py")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["functions"]), 1)

        fn = result["functions"][0]
        self.assertEqual(fn["name"], "greet")
        self.assertFalse(fn["is_async"])
        self.assertFalse(fn["is_method"])
        self.assertEqual(fn["docstring"], "Return a greeting message.")
        self.assertEqual(fn["return_annotation"], "str")
        self.assertEqual(len(fn["parameters"]["positional"]), 1)
        self.assertEqual(fn["parameters"]["positional"][0]["name"], "name")
        self.assertFalse(fn["parameters"]["positional"][0]["has_default"])
        self.assertEqual(len(fn["returns"]), 1)
        self.assertIn("Hello", fn["returns"][0]["value"])

    def test_positional_only_keyword_only_and_defaults(self):
        code = '''
def configure(host, port=8080, /, timeout=30, *, debug=False, retries, **extra):
    if debug:
        return True
    return
'''
        result = analyze_python_source(code, "config_fn.py")
        fn = result["functions"][0]
        pos = fn["parameters"]["positional"]
        kw_only = fn["parameters"]["keyword_only"]

        self.assertEqual(
            [(p["name"], p["kind"], p["has_default"], p["default"]) for p in pos],
            [
                ("host", "positional_only", False, None),
                ("port", "positional_only", True, "8080"),
                ("timeout", "positional_or_keyword", True, "30"),
            ],
        )
        self.assertEqual(
            [(p["name"], p["has_default"], p["default"]) for p in kw_only],
            [
                ("debug", True, "False"),
                ("retries", False, None),
            ],
        )
        self.assertEqual(fn["parameters"]["kwarg"], "extra")
        self.assertEqual([r["value"] for r in fn["returns"]], ["True", None])

    def test_async_function_and_nested_scope_returns(self):
        code = '''
async def fetch_data(url: str, *flags):
    def helper():
        return "inner"

    if not url:
        return None
    return helper()
'''
        result = analyze_python_source(code, "async_mod.py")
        fn = result["functions"][0]
        self.assertTrue(fn["is_async"])
        self.assertEqual(fn["parameters"]["vararg"], "flags")
        # Outer function should not include inner helper's return statement
        self.assertEqual([r["value"] for r in fn["returns"]], ["None", "helper()"])

    def test_class_and_methods_extraction(self):
        code = '''
class UserService(BaseService):
    """Handles user operations."""

    def get_user(self, user_id: int):
        """Fetch user by ID."""
        return {"id": user_id}

    async def deactivate(self, user_id: int, reason: str = "inactive"):
        return False
'''
        result = analyze_python_source(code, "service.py")
        self.assertEqual(len(result["classes"]), 1)
        cls = result["classes"][0]
        self.assertEqual(cls["name"], "UserService")
        self.assertEqual(cls["docstring"], "Handles user operations.")
        self.assertEqual(cls["bases"], ["BaseService"])
        self.assertEqual(len(cls["methods"]), 2)

        m1, m2 = cls["methods"]
        self.assertEqual(m1["name"], "get_user")
        self.assertTrue(m1["is_method"])
        self.assertEqual(m1["docstring"], "Fetch user by ID.")

        self.assertEqual(m2["name"], "deactivate")
        self.assertTrue(m2["is_async"])
        self.assertEqual(m2["parameters"]["positional"][2]["default"], "'inactive'")

    def test_syntax_error_does_not_crash_project_scan(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            valid_path = os.path.join(tmpdir, "valid.py")
            broken_path = os.path.join(tmpdir, "broken.py")

            with open(valid_path, "w", encoding="utf-8") as f:
                f.write("def ok():\n    return 42\n")
            with open(broken_path, "w", encoding="utf-8") as f:
                f.write("def broken(:\n    pass\n")

            report = analyze_python_project(tmpdir)
            self.assertEqual(report["summary"]["files_scanned"], 2)
            self.assertEqual(report["summary"]["files_with_errors"], 1)
            self.assertEqual(report["summary"]["total_functions"], 1)

            statuses = {item["file"]: item["status"] for item in report["files"]}
            self.assertEqual(statuses["valid.py"], "ok")
            self.assertEqual(statuses["broken.py"], "syntax_error")


if __name__ == "__main__":
    unittest.main()
