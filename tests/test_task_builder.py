"""Tests for task-builder heuristics (task type, context bracket, test files)."""

from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import (
    TaskBuilder,
    _classify_task_type,
    _get_context_bracket,
)
from schema.instance import TaskType


def _pr(title: str, body: str = "", labels=None, changed_files: int = 2) -> PullRequestCandidate:
    return PullRequestCandidate(
        repo="owner/repo", pr_number=1, issue_number=None, title=title, body=body,
        merged_at="2026-01-01", base_sha="0" * 40, merge_sha="1" * 40,
        changed_files=changed_files, additions=10, deletions=5, labels=labels or [],
    )


class TestClassifyTaskType:
    def test_bug_fix_by_keyword(self):
        assert _classify_task_type(_pr("Fix crash in parser")) == TaskType.BUG_FIX

    def test_bug_fix_by_label(self):
        assert _classify_task_type(_pr("Repair parsing", labels=["bug"])) == TaskType.BUG_FIX

    def test_refactoring(self):
        assert _classify_task_type(_pr("Refactor storage layer")) == TaskType.REFACTORING

    def test_feature(self):
        assert _classify_task_type(_pr("Add streaming support")) == TaskType.FEATURE_INTEGRATION

    def test_architecture(self):
        assert _classify_task_type(_pr("Architecture migration to plugin system")) == TaskType.ARCHITECTURE_CHANGE

    def test_cross_component_debug(self):
        # NB: the word "debug" contains "bug" and would match the bug-fix
        # keyword rule first, so use the "trace" signal to reach this branch.
        pr = _pr("Investigate race", body="trace logs", changed_files=6)
        assert _classify_task_type(pr) == TaskType.CROSS_COMPONENT_DEBUG

    def test_default_is_bug_fix(self):
        assert _classify_task_type(_pr("Update something")) == TaskType.BUG_FIX


class TestContextBracket:
    def test_boundaries(self):
        assert _get_context_bracket(0) == "32K"
        assert _get_context_bracket(32_000) == "32K"
        assert _get_context_bracket(32_001) == "64K"
        assert _get_context_bracket(64_000) == "64K"
        assert _get_context_bracket(128_000) == "128K"
        assert _get_context_bracket(256_000) == "256K"
        assert _get_context_bracket(512_000) == "512K"
        assert _get_context_bracket(512_001) == "1M"
        assert _get_context_bracket(10_000_000) == "1M"


class TestIsTestFile:
    def test_conventions(self):
        assert TaskBuilder.is_test_file("tests/test_app.py")
        assert TaskBuilder.is_test_file("src/foo_test.py")
        assert TaskBuilder.is_test_file("src/app.test.ts")
        assert TaskBuilder.is_test_file("src/app.spec.js")
        assert not TaskBuilder.is_test_file("src/app.py")
        assert not TaskBuilder.is_test_file("README.md")


class TestExtractTestCases:
    def test_python_diff(self):
        diff = "+def test_chunking():\n+    pass\n+class TestSerializer:\n"
        assert TaskBuilder._extract_test_cases(diff, "Python") == ["TestSerializer", "test_chunking"]

    def test_python_hunk_header(self):
        diff = "@@ -10,3 +10,4 @@ def test_existing():\n"
        assert TaskBuilder._extract_test_cases(diff, "Python") == ["test_existing"]

    def test_js_diff(self):
        diff = "+it('should render', () => {});\n test(\"works too\", () => {});\n"
        assert TaskBuilder._extract_test_cases(diff, "JavaScript") == ["should render", "works too"]

    def test_empty_diff(self):
        assert TaskBuilder._extract_test_cases("", "Python") == []

    def test_dedup_and_sort(self):
        diff = "+def test_b():\n+def test_a():\n+def test_b():\n"
        assert TaskBuilder._extract_test_cases(diff, "Python") == ["test_a", "test_b"]
