"""Assemble final LongContextInstance objects from mined PRs and analysis results."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import tiktoken

from schema.instance import (
    LongContextInstance,
    TaskType,
    DependencyGraph,
    DifficultyCertificate,
)
from .pr_miner import PullRequestCandidate


_TOKEN_ENCODING = "cl100k_base"  # GPT-4 / Gemini-compatible tokenizer


def _count_tokens(text: str) -> int:
    enc = tiktoken.get_encoding(_TOKEN_ENCODING)
    return len(enc.encode(text))


def _classify_task_type(candidate: PullRequestCandidate) -> TaskType:
    """Heuristic task type classification from PR metadata."""
    title = candidate.title.lower()
    body = (candidate.body or "").lower()
    text = title + "\n" + body
    labels = {l.lower() for l in candidate.labels}

    if "bug" in labels or "fix" in text or "bug" in text or "crash" in text or "error" in text or "failure" in text:
        return TaskType.BUG_FIX
    if "refactor" in text or "cleanup" in text or "refactoring" in labels or "deprecat" in text:
        return TaskType.REFACTORING
    if "feature" in labels or "feat" in text or "add" in text or "support" in text or "implement" in text:
        return TaskType.FEATURE_INTEGRATION
    if "architect" in text or "migration" in text or "redesign" in text or "restructure" in text:
        return TaskType.ARCHITECTURE_CHANGE

    # Cross-component debug if many files and has "debug" / "trace" signals
    if candidate.changed_files >= 5 and ("debug" in text or "trace" in text or "investigate" in text):
        return TaskType.CROSS_COMPONENT_DEBUG

    return TaskType.BUG_FIX


def _get_context_bracket(num_tokens: int) -> str:
    if num_tokens <= 32_000:
        return "32K"
    elif num_tokens <= 64_000:
        return "64K"
    elif num_tokens <= 128_000:
        return "128K"
    elif num_tokens <= 256_000:
        return "256K"
    elif num_tokens <= 512_000:
        return "512K"
    else:
        return "1M"


class TaskBuilder:
    """Build LongContextInstance objects from raw PR data + analysis artifacts."""

    def build(
        self,
        candidate: PullRequestCandidate,
        dep_graph: DependencyGraph,
        certificate: DifficultyCertificate,
        file_contents: dict[str, str] | None = None,
        gold_diff: str | None = None,
        test_diff: str | None = None,
        test_cmd: str = "",
        repo_root: Path | None = None,
    ) -> LongContextInstance:
        problem_statement = self._build_problem_statement(candidate)
        patch = gold_diff or ""
        test_patch = test_diff or ""
        
        # files_involved: only non-test files
        files_involved = [f for f in candidate.file_paths if not self.is_test_file(f)]
        if not files_involved:
            files_involved = candidate.file_paths

        languages = sorted(candidate.languages_touched)
        primary_lang = languages[0] if languages else "Unknown"

        # Parse test cases (FAIL_TO_PASS) from test_diff
        extracted_tests = self._extract_test_cases(test_patch, primary_lang)
        fail_to_pass = json.dumps(extracted_tests)

        # Parse regression tests (PASS_TO_PASS) from existing files in repo
        pass_to_pass_list = []
        if repo_root:
            pass_to_pass_list = self._extract_regression_tests(repo_root, primary_lang, excluded_tests=extracted_tests)
        pass_to_pass = json.dumps(pass_to_pass_list)

        # Context files: involved files + their 1st-degree dependencies in the graph (excluding test files)
        context_set = set(files_involved)
        for edge in dep_graph.edges:
            if edge.source in files_involved:
                if not self.is_test_file(edge.target):
                    context_set.add(edge.target)
            if edge.target in files_involved:
                if not self.is_test_file(edge.source):
                    context_set.add(edge.source)
        
        context_files = sorted(list(context_set))

        # Estimate context window tokens
        context_tokens = 0
        if file_contents:
            # Gather all content for context files that we have loaded
            gathered_content = []
            for path in context_files:
                if path in file_contents:
                    gathered_content.append(file_contents[path])
            if gathered_content:
                context_tokens = _count_tokens("\n".join(gathered_content))

        return LongContextInstance(
            instance_id=candidate.instance_id,
            repo=candidate.repo,
            base_commit=candidate.base_sha,
            problem_statement=problem_statement,
            patch=patch,
            test_patch=test_patch,
            FAIL_TO_PASS=fail_to_pass,
            PASS_TO_PASS=pass_to_pass,
            version="",
            environment_setup_commit="",
            hints_text="",
            created_at=candidate.merged_at,
            language=primary_lang,
            languages=languages,
            task_type=_classify_task_type(candidate),
            files_involved=files_involved,
            context_files=context_files,
            num_context_tokens=context_tokens,
            context_bracket=_get_context_bracket(context_tokens),
            dependency_graph=dep_graph,
            difficulty_score=certificate.overall_score,
            difficulty_certificate=certificate,
            min_context_window=context_tokens,
            test_cmd=test_cmd,
        )

    @staticmethod
    def is_test_file(path: str) -> bool:
        """Heuristics to identify test files."""
        path_lower = path.lower()
        return (
            "test" in path_lower or
            "spec" in path_lower or
            path_lower.endswith(("_test.py", ".test.ts", ".test.js", ".spec.ts", ".spec.js"))
        )

    @staticmethod
    def _extract_test_cases(test_diff: str, language: str) -> list[str]:
        """Extract test case names from test diff lines (added/context) or hunk headers."""
        if not test_diff:
            return []
        test_cases = []
        if language == "Python":
            # Matches +def test_something, def test_something, +class TestSomething, class TestSomething in diff context
            matches = re.findall(r"^[ +]\s*(?:def|class)\s+(test_[a-zA-Z0-9_]+|Test[a-zA-Z0-9_]+)", test_diff, re.MULTILINE)
            test_cases.extend(matches)
            # Matches hunk headers containing def test_something or class TestSomething
            hunk_matches = re.findall(r"^@@.*@@\s*(?:def|class)\s+(test_[a-zA-Z0-9_]+|Test[a-zA-Z0-9_]+)", test_diff, re.MULTILINE)
            test_cases.extend(hunk_matches)
        elif language in ("JavaScript", "TypeScript"):
            # Matches +it('should do ...'), it('should do ...') in diff context
            matches = re.findall(r"^[ +]\s*(?:it|test)\s*\(\s*['\"]([^'\"]+)['\"]", test_diff, re.MULTILINE)
            test_cases.extend(matches)
            # Matches hunk headers containing it('should...') or test('should...')
            hunk_matches = re.findall(r"^@@.*@@\s*(?:it|test)\s*\(\s*['\"]([^'\"]+)['\"]", test_diff, re.MULTILINE)
            test_cases.extend(hunk_matches)
        return sorted(list(set(test_cases)))

    @staticmethod
    def _extract_regression_tests(repo_root: Path, language: str, excluded_tests: list[str], limit: int = 30) -> list[str]:
        """Find existing test files and parse test function names for regression validation."""
        test_files = []
        ignored_dirs = {".git", "node_modules", "venv", "env", ".pytest_cache", "__pycache__", "build", "dist", "fixtures"}
        
        visited_count = 0
        max_visited = 10000
        
        def walk_dir(current_dir: Path):
            nonlocal visited_count
            if visited_count > max_visited:
                return
            try:
                for entry in sorted(list(current_dir.iterdir())):
                    visited_count += 1
                    if visited_count > max_visited:
                        return
                    if entry.is_dir():
                        if entry.name not in ignored_dirs:
                            walk_dir(entry)
                    elif entry.is_file():
                        if entry.suffix in (".py", ".ts", ".js", ".jsx", ".tsx"):
                            rel_path = str(entry.relative_to(repo_root))
                            if TaskBuilder.is_test_file(rel_path):
                                test_files.append(entry)
            except Exception:
                pass

        walk_dir(repo_root)
        
        reg_tests = []
        # Sample first 25 test files to get a good set of regression tests
        for filepath in test_files[:25]:
            try:
                content = filepath.read_text(errors="replace")
                if language == "Python":
                    matches = re.findall(r"^\s*def\s+(test_[a-zA-Z0-9_]+)", content, re.MULTILINE)
                    reg_tests.extend(matches)
                elif language in ("JavaScript", "TypeScript"):
                    matches = re.findall(r"^\s*(?:it|test)\s*\(\s*['\"]([^'\"]+)['\"]", content, re.MULTILINE)
                    reg_tests.extend(matches)
            except Exception:
                pass
        
        # Filter out tests that are in excluded_tests to avoid overlap
        filtered = [t for t in reg_tests if t not in excluded_tests]
        return sorted(list(set(filtered)))[:limit]

    @staticmethod
    def _build_problem_statement(candidate: PullRequestCandidate) -> str:
        parts = [f"# {candidate.title}\n"]
        if candidate.linked_issue:
            issue = candidate.linked_issue
            parts.append(f"## Issue #{candidate.issue_number}\n")
            parts.append(issue.get("body", "") or "")
        elif candidate.body:
            parts.append(candidate.body)
        return "\n\n".join(parts)

    @staticmethod
    def get_gold_diff(repo_root: Path, base_sha: str, merge_sha: str, files: list[str] | None = None) -> str:
        """Extract the gold diff between base and merge commits, optionally limited to files."""
        if files is not None and len(files) == 0:
            return ""
        cmd = ["git", "diff", base_sha, merge_sha]
        if files:
            cmd.extend(["--"] + files)
        try:
            result = subprocess.run(
                cmd,
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return result.stdout
        except Exception:
            return ""
