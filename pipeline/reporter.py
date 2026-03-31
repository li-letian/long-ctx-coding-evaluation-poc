"""Aggregate evaluation results and generate reports."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from schema.instance import EvalResult, EvalMode, FailureCategory, LongContextInstance


class Reporter:
    """Generate structured reports from evaluation results."""

    def __init__(self, model_name: str, eval_mode: EvalMode) -> None:
        self._model_name = model_name
        self._eval_mode = eval_mode

    def generate_report(
        self,
        instances: list[LongContextInstance],
        results: list[EvalResult],
    ) -> dict[str, Any]:
        """Produce a full evaluation report."""
        inst_map = {i.instance_id: i for i in instances}

        resolved_count = sum(1 for r in results if r.resolved)
        total = len(results)

        report: dict[str, Any] = {
            "run_id": f"{self._model_name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
            "model": self._model_name,
            "eval_mode": self._eval_mode.value,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total_instances": total,
                "resolved": resolved_count,
                "resolution_rate": round(resolved_count / max(total, 1), 4),
                "avg_duration_seconds": self._avg([r.duration_seconds for r in results]),
                "avg_cost_usd": self._avg([r.cost_usd for r in results]),
                "total_cost_usd": round(sum(r.cost_usd for r in results), 2),
            },
            "by_context_bracket": self._group_by(
                results, inst_map, lambda i: i.context_bracket
            ),
            "by_language": self._group_by(
                results, inst_map, lambda i: i.language
            ),
            "by_task_type": self._group_by(
                results, inst_map, lambda i: i.task_type.value
            ),
            "failure_distribution": self._failure_distribution(results),
            "results": [self._result_summary(r) for r in results],
        }
        return report

    def save_report(
        self,
        report: dict[str, Any],
        output_path: Path,
    ) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2, default=str) + "\n")

    # ── Grouping helpers ──────────────────────────────────────────────

    @staticmethod
    def _group_by(
        results: list[EvalResult],
        inst_map: dict[str, LongContextInstance],
        key_fn: Any,
    ) -> dict[str, dict[str, Any]]:
        groups: dict[str, list[EvalResult]] = defaultdict(list)
        for r in results:
            inst = inst_map.get(r.instance_id)
            if inst:
                k = key_fn(inst)
                groups[k].append(r)

        out: dict[str, dict[str, Any]] = {}
        for k, group_results in sorted(groups.items()):
            resolved = sum(1 for r in group_results if r.resolved)
            total = len(group_results)
            out[k] = {
                "total": total,
                "resolved": resolved,
                "rate": round(resolved / max(total, 1), 4),
            }
        return out

    @staticmethod
    def _failure_distribution(results: list[EvalResult]) -> dict[str, int]:
        counter = Counter(r.failure_category.value for r in results)
        return dict(sorted(counter.items()))

    @staticmethod
    def _result_summary(r: EvalResult) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "instance_id": r.instance_id,
            "resolved": r.resolved,
            "failure_category": r.failure_category.value,
            "duration_seconds": round(r.duration_seconds, 1),
            "cost_usd": round(r.cost_usd, 2),
        }
        if r.failure_reason:
            summary["failure_reason"] = r.failure_reason
        if r.trajectory:
            summary["trajectory_summary"] = {
                "total_turns": r.trajectory.total_turns,
                "files_read": len(r.trajectory.files_read),
                "files_edited": len(r.trajectory.files_edited),
                "shell_commands": len(r.trajectory.shell_commands),
            }
        return summary

    @staticmethod
    def _avg(values: list[float]) -> float:
        return round(sum(values) / max(len(values), 1), 2)
