"""Failure mode classification based on agent trajectories.

Taxonomy (derived from production coding-agent failure modes):
- Context Selection: Agent failed to locate or read the relevant files
- Reasoning Chain Break: Agent found correct files but reasoned incorrectly
- Tool Misuse: Wrong tool chosen or incorrect parameters
- Partial Fix: Fixed symptom but not root cause (passes weak tests, fails strong)
- Context Overflow: Agent hit context window limit mid-task
- Environment Failure: Infrastructure issue (build, deps, Docker), not model's fault
"""

from __future__ import annotations

from schema.instance import (
    EvalResult,
    FailureCategory,
    AgentTrajectory,
    LongContextInstance,
)


class FailureTaxonomyClassifier:
    """Classify evaluation failures into structured categories.

    Uses heuristics on agent trajectory (when available) and test results
    to assign the most likely failure mode.
    """

    def classify(
        self,
        instance: LongContextInstance,
        result: EvalResult,
    ) -> FailureCategory:
        """Determine the primary failure mode for a non-resolved result."""
        if result.resolved:
            return FailureCategory.SUCCESS

        if result.failure_category == FailureCategory.ENVIRONMENT_FAILURE:
            return FailureCategory.ENVIRONMENT_FAILURE

        trajectory = result.trajectory
        if not trajectory:
            return self._classify_from_patch(instance, result)

        return self._classify_from_trajectory(instance, result, trajectory)

    def classify_batch(
        self,
        instances: list[LongContextInstance],
        results: list[EvalResult],
    ) -> list[EvalResult]:
        """Classify failures for a batch and update results in-place."""
        inst_map = {i.instance_id: i for i in instances}
        for result in results:
            inst = inst_map.get(result.instance_id)
            if inst and not result.resolved:
                result.failure_category = self.classify(inst, result)
        return results

    def _classify_from_trajectory(
        self,
        instance: LongContextInstance,
        result: EvalResult,
        trajectory: AgentTrajectory,
    ) -> FailureCategory:
        # Check for context overflow signals
        if self._detect_context_overflow(trajectory):
            return FailureCategory.CONTEXT_OVERFLOW

        # Check if agent found the right files
        required_files = set(instance.files_involved)
        files_read = set(trajectory.files_read)
        coverage = len(required_files & files_read) / max(len(required_files), 1)

        if coverage < 0.5:
            return FailureCategory.CONTEXT_SELECTION

        # Check for tool misuse patterns
        if self._detect_tool_misuse(trajectory):
            return FailureCategory.TOOL_MISUSE

        # If agent read the right files but produced a patch that partially works
        if result.model_patch and result.tests_passed > 0:
            return FailureCategory.PARTIAL_FIX

        # Agent found files, used tools correctly, but reasoning was wrong
        return FailureCategory.REASONING_CHAIN_BREAK

    def _classify_from_patch(
        self,
        instance: LongContextInstance,
        result: EvalResult,
    ) -> FailureCategory:
        """Classify when no trajectory is available (direct patch mode)."""
        if not result.model_patch:
            return FailureCategory.CONTEXT_SELECTION

        if result.tests_passed > 0 and result.tests_failed > 0:
            return FailureCategory.PARTIAL_FIX

        return FailureCategory.REASONING_CHAIN_BREAK

    @staticmethod
    def _detect_context_overflow(trajectory: AgentTrajectory) -> bool:
        """Heuristic: context overflow if agent had many reads then stopped."""
        read_count = sum(
            1 for tc in trajectory.tool_calls if tc.tool_name in ("read_file", "read_many_files")
        )
        edit_count = sum(
            1 for tc in trajectory.tool_calls if tc.tool_name in ("replace", "write_file")
        )
        # Many reads but no edits suggests the agent ran out of context
        if read_count > 10 and edit_count == 0:
            return True
        # Check for truncation indicators in results
        for tc in trajectory.tool_calls:
            if "truncated" in tc.result_summary.lower():
                return True
        return False

    @staticmethod
    def _detect_tool_misuse(trajectory: AgentTrajectory) -> bool:
        """Heuristic: tool misuse if there are error patterns in tool results."""
        error_count = 0
        for tc in trajectory.tool_calls:
            summary_lower = tc.result_summary.lower()
            if any(sig in summary_lower for sig in ("error", "not found", "invalid", "failed")):
                error_count += 1
        return error_count >= 3


def generate_failure_report(
    instances: list[LongContextInstance],
    results: list[EvalResult],
) -> dict:
    """Generate a structured failure analysis report."""
    classifier = FailureTaxonomyClassifier()
    classified = classifier.classify_batch(instances, results)

    failures = [r for r in classified if not r.resolved]
    if not failures:
        return {"total_failures": 0, "categories": {}, "examples": []}

    from collections import Counter
    dist = Counter(r.failure_category.value for r in failures)

    examples = []
    for r in failures[:10]:
        inst = next((i for i in instances if i.instance_id == r.instance_id), None)
        examples.append({
            "instance_id": r.instance_id,
            "category": r.failure_category.value,
            "reason": r.failure_reason,
            "language": inst.language if inst else "unknown",
            "context_bracket": inst.context_bracket if inst else "unknown",
            "difficulty_score": inst.difficulty_score if inst else 0.0,
        })

    return {
        "total_failures": len(failures),
        "categories": dict(sorted(dist.items())),
        "failure_rate_by_category": {
            k: round(v / len(failures), 3) for k, v in sorted(dist.items())
        },
        "examples": examples,
    }
