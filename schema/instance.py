"""Dataset schema for Long-Context & Complex Reasoning Coding Evaluation.

Designed for SWE-bench harness compatibility while allowing sample data to
store only source-backed fields and omit optional long-context annotations.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class TaskType(str, Enum):
    BUG_FIX = "bug_fix"
    FEATURE_INTEGRATION = "feature_integration"
    REFACTORING = "refactoring"
    ARCHITECTURE_CHANGE = "architecture_change"
    CROSS_COMPONENT_DEBUG = "cross_component_debug"


class EvalMode(str, Enum):
    AGENTIC = "agentic"
    DIRECT_PATCH = "direct_patch"


class FailureCategory(str, Enum):
    CONTEXT_SELECTION = "context_selection"
    REASONING_CHAIN_BREAK = "reasoning_chain_break"
    TOOL_MISUSE = "tool_misuse"
    PARTIAL_FIX = "partial_fix"
    CONTEXT_OVERFLOW = "context_overflow"
    ENVIRONMENT_FAILURE = "environment_failure"
    SUCCESS = "success"


# ---------------------------------------------------------------------------
# Dependency graph structures
# ---------------------------------------------------------------------------

class DependencyEdge(BaseModel):
    """A directed edge in the cross-file dependency graph."""
    source: str = Field(description="Source file path relative to repo root")
    target: str = Field(description="Target file path (imported / called)")
    relation: str = Field(
        default="import",
        description="Relation type: import | call | inherit | type_reference",
    )
    symbols: list[str] = Field(
        default_factory=list,
        description="Specific symbols involved (function names, class names, etc.)",
    )


class DependencyGraph(BaseModel):
    """Cross-file dependency graph for a task instance."""
    edges: list[DependencyEdge] = Field(default_factory=list)
    num_modules: int = Field(default=0, description="Number of distinct modules involved")
    max_depth: int = Field(default=0, description="Maximum dependency chain depth")
    coupling_score: float = Field(
        default=0.0,
        description="Cross-module coupling score (0-1). Higher means more tightly coupled",
    )


# ---------------------------------------------------------------------------
# Difficulty certification
# ---------------------------------------------------------------------------

class StaticAnalysisResult(BaseModel):
    """Results from Stage 1 static AST analysis."""
    files_touched: int = Field(description="Number of files modified in gold patch")
    cross_module_changes: bool = Field(
        description="Whether changes span multiple modules/packages"
    )
    import_chain_depth: int = Field(
        default=0, description="Depth of import chain from entry point to fix"
    )
    coupling_score: float = Field(default=0.0, description="Cross-module coupling (0-1)")
    cyclomatic_complexity: int = Field(default=1, description="McCabe cyclomatic complexity of the modified code")
    graph_distance: int = Field(default=-1, description="Shortest path distance between test files and touched files (-1 if no path)")
    afferent_coupling: int = Field(default=0, description="Number of other files that import/depend on the touched files")
    efferent_coupling: int = Field(default=0, description="Number of other files the touched files import/depend on")
    change_entropy: float = Field(default=0.0, description="File-level entropy of code changes in gold patch")
    is_mechanical: bool = Field(
        default=False,
        description="Whether change is mechanical (rename, doc-only, formatting)",
    )
    reasoning: str = Field(default="", description="Explanation of static analysis verdict")


class DynamicProbeResult(BaseModel):
    """Results from Stage 2 dynamic LLM probing."""
    num_probes: int = Field(default=3, description="Number of LLM probe attempts")
    partial_context_solves: int = Field(
        default=0,
        description="How many probes solved the task with only partial context",
    )
    contexts_used: list[list[str]] = Field(
        default_factory=list,
        description="File subsets provided in each probe attempt",
    )
    certified_hard: bool = Field(
        description="True if task could NOT be solved with partial context (>=2/3 failures)"
    )


class DifficultyCertificate(BaseModel):
    """Three-stage difficulty certification proof."""
    static_analysis: StaticAnalysisResult
    dynamic_probe: DynamicProbeResult | None = Field(
        default=None, description="None if filtered out at static stage"
    )
    environment_confirmed: bool = Field(
        default=False, description="Stage 3: gold patch verified in clean environment"
    )
    overall_score: float = Field(
        description="Composite difficulty score (0-1)"
    )

    @model_validator(mode="after")
    def _validate_score(self) -> "DifficultyCertificate":
        if not 0.0 <= self.overall_score <= 1.0:
            raise ValueError("overall_score must be in [0, 1]")
        return self


# ---------------------------------------------------------------------------
# Core dataset instance — SWE-bench compatible + long-context extensions
# ---------------------------------------------------------------------------

class LongContextInstance(BaseModel):
    """A single evaluation instance.

    The core fields (instance_id through environment_setup_commit) are
    wire-compatible with SWEbenchInstance so the standard Docker harness
    can consume them directly.
    """

    # ── SWE-bench compatible core ──────────────────────────────────────
    instance_id: str = Field(
        description='Stable identifier, e.g. "pallets__flask-5818"'
    )
    repo: str = Field(description='GitHub repo in "owner/repo" format')
    base_commit: str = Field(description="Commit SHA to check out before applying patch")
    problem_statement: str = Field(description="Issue text / task description for the model")
    patch: str = Field(description="Gold fix diff (unified diff format)")
    test_patch: str = Field(default="", description="Diff that adds/modifies tests for this issue")
    FAIL_TO_PASS: str = Field(
        default="[]",
        description="JSON list of test IDs that must flip fail→pass",
    )
    PASS_TO_PASS: str = Field(
        default="[]",
        description="JSON list of test IDs that must remain passing",
    )
    version: str = Field(default="", description="Repo version / release tag")
    environment_setup_commit: str = Field(
        default="", description="Commit for environment setup (deps install)"
    )
    hints_text: str = Field(default="", description="Optional hints (usually empty for hard tasks)")
    created_at: str = Field(default="", description="ISO timestamp of issue creation")

    # ── Long-context extensions ────────────────────────────────────────
    language: str = Field(
        default="",
        description="Primary programming language of the repo, if known",
    )
    languages: list[str] = Field(
        default_factory=list,
        description="All languages involved in this task",
    )
    task_type: TaskType = Field(
        default=TaskType.BUG_FIX, description="Category of engineering task"
    )
    files_involved: list[str] = Field(
        default_factory=list,
        description="Files the gold patch touches (relative paths)",
    )
    context_files: list[str] = Field(
        default_factory=list,
        description="Files an agent must read to understand the problem",
    )
    num_context_tokens: int = Field(
        default=0, description="Approximate token count of all context files"
    )
    context_bracket: str = Field(
        default="",
        description='Context length bracket: "32K"|"64K"|"128K"|"256K"|"512K"|"1M"',
    )
    dependency_graph: DependencyGraph = Field(default_factory=DependencyGraph)
    difficulty_score: float = Field(
        default=0.0, description="Certified difficulty (0-1)"
    )
    difficulty_certificate: DifficultyCertificate | None = Field(
        default=None, description="Full certification proof"
    )
    min_context_window: int = Field(
        default=0,
        description="Estimated minimum context window (tokens) needed to solve",
    )
    test_cmd: str = Field(
        default="",
        description="Shell command to run tests (e.g. 'pytest tests/')",
    )

    # ── Helpers ────────────────────────────────────────────────────────

    def to_swebench_dict(self) -> dict[str, Any]:
        """Export only SWE-bench compatible fields for the Docker harness."""
        return {
            "instance_id": self.instance_id,
            "repo": self.repo,
            "base_commit": self.base_commit,
            "problem_statement": self.problem_statement,
            "patch": self.patch,
            "test_patch": self.test_patch,
            "FAIL_TO_PASS": self.FAIL_TO_PASS,
            "PASS_TO_PASS": self.PASS_TO_PASS,
            "version": self.version,
            "environment_setup_commit": self.environment_setup_commit,
            "hints_text": self.hints_text,
            "created_at": self.created_at,
        }

    def to_prediction_entry(self, model_patch: str, model_name: str) -> dict[str, str]:
        """Format a model prediction for the SWE-bench harness."""
        return {
            "instance_id": self.instance_id,
            "model_patch": model_patch,
            "model_name_or_path": model_name,
        }

    @property
    def fail_to_pass_list(self) -> list[str]:
        return json.loads(self.FAIL_TO_PASS)

    @property
    def pass_to_pass_list(self) -> list[str]:
        return json.loads(self.PASS_TO_PASS)


# ---------------------------------------------------------------------------
# Agent trajectory & evaluation results
# ---------------------------------------------------------------------------

class ToolCall(BaseModel):
    """A single tool invocation in an agent's trajectory."""
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_summary: str = Field(default="", description="Truncated result for logging")
    duration_ms: int = Field(default=0)
    timestamp: str = Field(default="")


class AgentTrajectory(BaseModel):
    """Full record of an agent's tool-use sequence for one task."""
    instance_id: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    total_turns: int = Field(default=0)
    total_tokens_used: int = Field(default=0)
    files_read: list[str] = Field(default_factory=list)
    files_edited: list[str] = Field(default_factory=list)
    shell_commands: list[str] = Field(default_factory=list)
    duration_seconds: float = Field(default=0.0)


class EvalResult(BaseModel):
    """Evaluation result for a single instance."""

    model_config = {"protected_namespaces": ()}

    instance_id: str
    model_name: str
    eval_mode: EvalMode
    resolved: bool = Field(description="Whether all FAIL_TO_PASS tests now pass")
    model_patch: str = Field(default="", description="Patch generated by the model")
    tests_passed: int = Field(default=0)
    tests_failed: int = Field(default=0)
    tests_errored: int = Field(default=0)
    failure_category: FailureCategory = Field(default=FailureCategory.SUCCESS)
    failure_reason: str = Field(default="")
    trajectory: AgentTrajectory | None = Field(
        default=None, description="Only populated in agentic mode"
    )
    cost_usd: float = Field(default=0.0, description="API cost for this instance")
    duration_seconds: float = Field(default=0.0)
