import unittest

from backend.analyzer.code_analyzer import analyze_python_source
from backend.analyzer.consistency_checker import run_consistency_checks
from backend.analyzer.markdown_analyzer import analyze_markdown_source
from backend.services.scoring_service import (
    SCORE_DISCLAIMER,
    SEVERITY_WEIGHTS,
    calculate_freshness_score,
    classify_issue_severity,
)


def _wrap_reports(py_sources: dict[str, str], md_sources: dict[str, str]):
    py_files = [analyze_python_source(src, path) for path, src in py_sources.items()]
    md_files = [analyze_markdown_source(src, path) for path, src in md_sources.items()]
    # Return in the format expected by run_consistency_checks: dict mapping language to report
    return {"Python": {"files": py_files}}, {"files": md_files}


class TestConsistencyChecker(unittest.TestCase):
    def test_clean_consistent_project_has_zero_issues(self):
        py = {
            "students.py": '''
def add_student(name, email):
    """Add a student."""
    return {"name": name, "email": email}

def _internal_helper():
    pass
'''
        }
        md = {
            "README.md": """# Student Management System

### add_student(name, email)

Returns: dictionary with student details

```python
add_student("Alice", "alice@example.com")
```
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        self.assertEqual(result["summary"]["total_issues"], 0)
        self.assertEqual(result["summary"]["freshness_score"], 100)

    def test_undocumented_function_detected(self):
        py = {
            "auth.py": "def login(username):\n    return True\n\ndef logout():\n    pass\n"
        }
        md = {"README.md": "### login(username)\n"}
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)

        undoc = next(i for i in result["issues"] if i["title"] == "Undocumented Function")
        self.assertEqual(undoc["function_name"], "logout")
        self.assertEqual(undoc["source_file"], "auth.py")
        self.assertEqual(undoc["doc_file"], "README.md")
        self.assertEqual(undoc["severity"], "Medium")

    def test_documented_function_not_found_and_outdated_name(self):
        py = {"auth.py": "def authenticate_user(token):\n    return bool(token)\n"}
        md = {
            "README.md": """# Docs

### authenticat_user(token)

### delete_everything()

Call `print()` for debugging.
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        titles_by_fn = {i["function_name"]: i["title"] for i in result["issues"]}

        self.assertEqual(titles_by_fn.get("authenticat_user"), "Outdated Function Name")
        self.assertEqual(titles_by_fn.get("delete_everything"), "Documented Function Not Found")
        self.assertNotIn("print", titles_by_fn)

    def test_parameter_mismatch_and_missing_documented_parameter(self):
        py = {"tokens.py": "def create_token(user_id, expires_in=3600):\n    return 'tok'\n"}
        md = {
            "README.md": """### create_token()

Parameters:
- user_id
- legacy_flag
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        titles = [i["title"] for i in result["issues"]]

        self.assertIn("Function Parameter Mismatch", titles)
        self.assertIn("Missing Documented Parameter", titles)

    def test_return_information_checks(self):
        py = {
            "ops.py": """def save_record(item):
    print(item)

def fetch_record(item_id):
    return {"id": item_id}
"""
        }
        md = {
            "README.md": """### save_record(item)

Returns: Saved record dictionary

### fetch_record(item_id)

Returns: None
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        by_fn = {i["function_name"]: i for i in result["issues"]}

        self.assertEqual(by_fn["save_record"]["title"], "Missing or Changed Return Information")
        self.assertEqual(by_fn["fetch_record"]["title"], "Changed Return Information")

    def test_outdated_code_example_checks(self):
        py = {"students.py": "def add_student(name, email):\n    return True\n"}
        md = {
            "README.md": """### add_student(name, email)

```python
add_student("Alice")
```

```python
add_student("Bob", "bob@example.com", role="admin")
```

```bash
not valid python syntax ===
```
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        example_issues = [i for i in result["issues"] if i["title"] == "Outdated Code Example"]
        self.assertEqual(len(example_issues), 2)

    def test_ambiguous_function_names_do_not_trigger_uncertain_param_errors(self):
        py = {
            "a.py": "def process(x):\n    return x\n",
            "b.py": "def process(x, y):\n    return x + y\n",
        }
        md = {"README.md": "### process(x)\n"}
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        self.assertEqual(result["summary"]["total_issues"], 0)

    def test_bare_heading_function_names_student_case(self):
        py = {
            "student.py": '''
def add_student(name, email, usn):
    return {"name": name, "email": email, "usn": usn}

def delete_student(usn):
    print("Student deleted")
'''
        }
        md = {
            "README.md": """# Student Management System

## Functions

### add_student

Parameters:
- name
- email

### update_student

Parameters:
- usn
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        self.assertEqual(result["summary"]["total_issues"], 3)

        by_fn = {i["function_name"]: i for i in result["issues"]}
        self.assertEqual(by_fn["add_student"]["title"], "Missing Documented Parameter")
        self.assertEqual(by_fn["delete_student"]["title"], "Undocumented Function")
        self.assertEqual(by_fn["update_student"]["title"], "Documented Function Not Found")
        self.assertEqual(by_fn["add_student"]["doc_file"], "README.md")
        self.assertEqual(by_fn["delete_student"]["doc_file"], "README.md")
        self.assertEqual(by_fn["update_student"]["doc_file"], "README.md")

    def test_bare_heading_generalizes_to_other_function_names(self):
        py = {
            "billing.py": "def calculate_invoice(order_id, tax_rate):\n    return order_id * tax_rate\n\ndef send_receipt(email):\n    return True\n"
        }
        md = {
            "docs/api.md": """# Billing Service

## Functions

### calculate_invoice

Parameters:
- order_id

### archive_invoice

Parameters:
- order_id
"""
        }
        py_rep, md_rep = _wrap_reports(py, md)
        result = run_consistency_checks(py_rep, md_rep)
        self.assertEqual(result["summary"]["total_issues"], 3)

        by_fn = {i["function_name"]: i for i in result["issues"]}
        self.assertEqual(by_fn["calculate_invoice"]["title"], "Missing Documented Parameter")
        self.assertEqual(by_fn["send_receipt"]["title"], "Undocumented Function")
        self.assertEqual(by_fn["archive_invoice"]["title"], "Documented Function Not Found")


class TestScoringService(unittest.TestCase):
    def test_rule_based_severity_classification(self):
        self.assertEqual(classify_issue_severity("documented_function_not_found"), "High")
        self.assertEqual(classify_issue_severity("outdated_function_name"), "High")
        self.assertEqual(classify_issue_severity("parameter_mismatch"), "High")
        self.assertEqual(classify_issue_severity("missing_required_parameter"), "High")
        self.assertEqual(classify_issue_severity("outdated_code_example"), "High")
        self.assertEqual(classify_issue_severity("undocumented_function"), "Medium")
        self.assertEqual(classify_issue_severity("missing_optional_parameter"), "Medium")
        self.assertEqual(classify_issue_severity("changed_return_info"), "Medium")
        self.assertEqual(classify_issue_severity("minor_documentation_note"), "Low")
        self.assertEqual(classify_issue_severity("unknown_rule_fallback"), "Low")

    def test_no_detectable_documentation_returns_zero_percent(self):
        result = calculate_freshness_score(
            [{"severity": "Medium"}],
            has_detectable_docs=False,
            code_functions_count=3,
            documented_functions_count=0,
        )
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["percentage"], "0%")
        self.assertEqual(result["status"], "no_documentation")
        self.assertEqual(result["disclaimer"], SCORE_DISCLAIMER)

    def test_zero_issues_with_docs_returns_hundred_percent(self):
        result = calculate_freshness_score(
            [],
            has_detectable_docs=True,
            code_functions_count=4,
            documented_functions_count=4,
        )
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["percentage"], "100%")
        self.assertEqual(result["status"], "no_issues_detected")

    def test_score_accounts_for_issue_count_and_severity_weights(self):
        issues = [{"severity": "High"}, {"severity": "Medium"}, {"severity": "Low"}]
        result = calculate_freshness_score(
            issues,
            has_detectable_docs=True,
            code_functions_count=2,
            documented_functions_count=2,
        )
        self.assertEqual(result["weights"], SEVERITY_WEIGHTS)
        self.assertEqual(result["total_penalty"], 25)
        self.assertEqual(result["score"], 75)


if __name__ == "__main__":
    unittest.main()
