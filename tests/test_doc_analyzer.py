import os
import tempfile
import unittest

from backend.analyzer.doc_analyzer import (
    analyze_markdown_project,
    analyze_markdown_source,
)


class TestMarkdownAnalyzer(unittest.TestCase):
    def test_student_management_heading_and_parameters_list(self):
        md = """# Student Management System

## Functions

### add_student()

Parameters:
- name
- email
"""
        result = analyze_markdown_source(md, "README.md")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["headings"]), 3)
        self.assertEqual(result["headings"][0], {"level": 1, "text": "Student Management System", "line": 1, "file": "README.md"})

        self.assertEqual(len(result["documented_functions"]), 1)
        fn = result["documented_functions"][0]
        self.assertEqual(fn["name"], "add_student")
        self.assertEqual(fn["line"], 5)
        self.assertEqual(fn["pattern"], "heading_signature")
        self.assertEqual([p["name"] for p in fn["parameters"]], ["name", "email"])
        self.assertEqual([p["line"] for p in fn["parameters"]], [8, 9])

    def test_signature_params_and_code_examples(self):
        md = """## Authentication

### `create_token(user_id: int, expires_in=3600)`

Creates a signed session token.

```python
token = create_token(42, expires_in=600)
```
"""
        result = analyze_markdown_source(md, "docs/api.md")
        self.assertEqual(len(result["documented_functions"]), 1)
        fn = result["documented_functions"][0]
        self.assertEqual(fn["name"], "create_token")
        self.assertEqual([p["name"] for p in fn["parameters"]], ["user_id", "expires_in"])

        self.assertEqual(len(result["code_examples"]), 1)
        ex = result["code_examples"][0]
        self.assertEqual(ex["language"], "python")
        self.assertEqual(ex["line"], 7)
        self.assertEqual(ex["section"], "`create_token(user_id: int, expires_in=3600)`")
        self.assertIn("create_token(42", ex["code"])

    def test_inline_and_labeled_function_patterns_and_formatted_params(self):
        md = """# API

Use `verify_user()` before calling `get_profile(user_id)`.

Function: delete_student

Args:
- **student_id** (int): ID of the student
- `force` - Whether to hard delete
"""
        result = analyze_markdown_source(md, "docs/users.md")
        names = [fn["name"] for fn in result["documented_functions"]]
        self.assertEqual(names, ["verify_user", "get_profile", "delete_student"])

        delete_fn = result["documented_functions"][2]
        self.assertEqual(delete_fn["pattern"], "labeled_function")
        self.assertEqual([p["name"] for p in delete_fn["parameters"]], ["student_id", "force"])

    def test_empty_and_malformed_markdown(self):
        empty_res = analyze_markdown_source("   \n\n  ", "empty.md")
        self.assertEqual(empty_res["status"], "empty")
        self.assertEqual(empty_res["headings"], [])
        self.assertEqual(empty_res["documented_functions"], [])

        # Unclosed code fence is malformed Markdown, but should not crash
        malformed_md = """# Broken Doc

### `run_job()`

```python
run_job()
"""
        malformed_res = analyze_markdown_source(malformed_md, "broken.md")
        self.assertEqual(malformed_res["status"], "ok")
        self.assertEqual(malformed_res["documented_functions"][0]["name"], "run_job")
        self.assertEqual(len(malformed_res["code_examples"]), 1)

    def test_project_scan_prioritizes_readme(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "docs"), exist_ok=True)
            with open(os.path.join(tmpdir, "docs", "guide.md"), "w", encoding="utf-8") as f:
                f.write("## Helper\n\n### `helper_fn()`\n")
            with open(os.path.join(tmpdir, "README.md"), "w", encoding="utf-8") as f:
                f.write("# Project\n")
            with open(os.path.join(tmpdir, "docs", "empty.md"), "w", encoding="utf-8") as f:
                f.write("")

            report = analyze_markdown_project(tmpdir)
            self.assertEqual(report["summary"]["files_scanned"], 3)
            self.assertEqual(report["summary"]["empty_files"], 1)
            self.assertEqual(report["files"][0]["file"], "README.md")


if __name__ == "__main__":
    unittest.main()
