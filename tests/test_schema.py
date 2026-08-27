"""Tests for the LongContextInstance schema (SWE-bench wire compatibility)."""

import json

import pytest
from pydantic import ValidationError

from schema.instance import (
    DependencyEdge,
    DependencyGraph,
    DifficultyCertificate,
    DynamicProbeResult,
    EvalMode,
    FailureCategory,
    LongContextInstance,
    StaticAnalysisResult,
    TaskType,
)


def _make_instance(**overrides) -> LongContextInstance:
    fields = {
        "instance_id": "pallets__flask-5818",
        "repo": "pallets/flask",
        "base_commit": "0" * 40,
        "problem_statement": "Fix the bug",
        "patch": "diff --git a/app.py b/app.py\n...",
    }
    fields.update(overrides)
    return LongContextInstance(**fields)


class TestLongContextInstance:
    def test_minimal_construction(self):
        inst = _make_instance()
        assert inst.instance_id == "pallets__flask-5818"
        assert inst.task_type == TaskType.BUG_FIX

    def test_swe_bench_wire_fields(self):
        """The core fields a SWE-bench harness expects must exist and round-trip."""
        inst = _make_instance()
        payload = json.loads(inst.model_dump_json())
        for field in (
            "instance_id", "repo", "base_commit", "problem_statement",
            "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS",
            "version", "environment_setup_commit", "hints_text", "created_at",
        ):
            assert field in payload, f"missing SWE-bench field: {field}"
        # FAIL_TO_PASS / PASS_TO_PASS are JSON-encoded lists on the wire
        assert json.loads(payload["FAIL_TO_PASS"]) == []

    def test_fail_to_pass_roundtrip(self):
        inst = _make_instance(FAIL_TO_PASS=json.dumps(["tests/test_app.py::test_x"]))
        assert json.loads(inst.FAIL_TO_PASS) == ["tests/test_app.py::test_x"]

    def test_task_type_enum_enforced(self):
        with pytest.raises(ValidationError):
            _make_instance(task_type="not_a_task_type")

    def test_enum_values_stable(self):
        """Task-type vocab used across the dataset must not drift."""
        assert {t.value for t in TaskType} == {
            "bug_fix", "feature_integration", "refactoring",
            "architecture_change", "cross_component_debug",
        }
        assert EvalMode.AGENTIC.value == "agentic"
        assert FailureCategory.SUCCESS.value == "success"


class TestDependencyGraph:
    def test_edge_defaults(self):
        edge = DependencyEdge(source="a.py", target="b.py")
        assert edge.relation == "import"
        assert edge.symbols == []

    def test_graph_aggregates_edges(self):
        graph = DependencyGraph(edges=[
            DependencyEdge(source="a.py", target="b.py"),
            DependencyEdge(source="b.py", target="c.py"),
        ])
        assert len(graph.edges) == 2
        assert graph.num_modules == 0  # computed elsewhere, defaults to 0


class TestDifficultyCertificate:
    def _static(self) -> StaticAnalysisResult:
        return StaticAnalysisResult(files_touched=3, cross_module_changes=True)

    def test_score_bounds_validated(self):
        with pytest.raises(ValidationError):
            DifficultyCertificate(static_analysis=self._static(), overall_score=1.5)
        with pytest.raises(ValidationError):
            DifficultyCertificate(static_analysis=self._static(), overall_score=-0.1)

    def test_valid_certificate(self):
        cert = DifficultyCertificate(
            static_analysis=self._static(),
            dynamic_probe=DynamicProbeResult(certified_hard=True),
            overall_score=0.8,
        )
        assert cert.dynamic_probe.certified_hard is True
        assert cert.environment_confirmed is False

    def test_static_analysis_defaults(self):
        s = self._static()
        assert s.graph_distance == -1
        assert s.is_mechanical is False
