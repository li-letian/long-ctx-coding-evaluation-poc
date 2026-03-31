"""Assemble final LongContextInstance objects from mined PRs and analysis results."""

from __future__ import annotations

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
    labels = {l.lower() for l in candidate.labels}

    if "bug" in labels or "fix" in title or "bug" in title:
        return TaskType.BUG_FIX
    if "refactor" in title or "cleanup" in title or "refactoring" in labels:
        return TaskType.REFACTORING
    if "feature" in labels or "feat" in title or "add" in title:
        return TaskType.FEATURE_INTEGRATION
    if "architect" in title or "migration" in title:
        return TaskType.ARCHITECTURE_CHANGE

    # Cross-component debug if many files and has "debug" / "trace" signals
    if candidate.changed_files >= 5 and ("debug" in title or "trace" in title):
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
        test_cmd: str = "",
    ) -> LongContextInstance:
        problem_statement = self._build_problem_statement(candidate)
        patch = gold_diff or ""
        files_involved = candidate.file_paths
        languages = sorted(candidate.languages_touched)
        primary_lang = languages[0] if languages else "Unknown"

        context_tokens = 0
        context_files: list[str] = []
        if file_contents:
            context_files = list(file_contents.keys())
            all_text = "\n".join(file_contents.values())
            context_tokens = _count_tokens(all_text)

        return LongContextInstance(
            instance_id=candidate.instance_id,
            repo=candidate.repo,
            base_commit=candidate.base_sha,
            problem_statement=problem_statement,
            patch=patch,
            test_patch="",
            FAIL_TO_PASS="[]",
            PASS_TO_PASS="[]",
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
    def get_gold_diff(repo_root: Path, base_sha: str, merge_sha: str) -> str:
        """Extract the gold diff between base and merge commits."""
        try:
            result = subprocess.run(
                ["git", "diff", base_sha, merge_sha],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return result.stdout
        except Exception:
            return ""
