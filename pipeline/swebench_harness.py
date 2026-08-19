"""Verification via SWE-bench-compatible Docker harness.

Wraps the standard swebench.harness.run_evaluation pipeline to grade
model patches against the gold test suite.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from schema.instance import LongContextInstance, EvalResult, FailureCategory


class SWEBenchHarness:
    """Grade model patches using the SWE-bench Docker harness.

    In PoC mode (no Docker), falls back to a lightweight local test runner
    that applies the patch and runs the test command directly.
    """

    def __init__(
        self,
        use_docker: bool = False,
        swebench_path: str | None = None,
        max_workers: int = 4,
        timeout: int = 300,
        clones_dir: str | Path | None = None,
    ) -> None:
        self._use_docker = use_docker
        self._swebench_path = swebench_path
        self._max_workers = max_workers
        self._timeout = timeout
        if clones_dir:
            self._clones_dir = Path(clones_dir).resolve()
        else:
            self._clones_dir = Path(__file__).resolve().parent.parent / "scratch" / "clones"

    def grade(
        self,
        instance: LongContextInstance,
        model_patch: str,
        work_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Grade a single prediction against the instance's test suite."""
        if self._use_docker and self._swebench_path:
            return self._grade_docker(instance, model_patch)
        else:
            return self._grade_local(instance, model_patch, work_dir)

    def grade_batch(
        self,
        instances: list[LongContextInstance],
        results: list[EvalResult],
    ) -> list[EvalResult]:
        """Grade a batch of predictions and update EvalResult objects."""
        for inst, result in zip(instances, results):
            if not result.model_patch:
                result.resolved = False
                result.failure_category = FailureCategory.CONTEXT_SELECTION
                continue
            try:
                owner, name = inst.repo.split("/")
                work_dir = self._clones_dir / f"{owner}__{name}"
                grade_output = self.grade(inst, result.model_patch, work_dir=work_dir)
                result.resolved = grade_output.get("resolved", False)
                result.tests_passed = grade_output.get("tests_passed", 0)
                result.tests_failed = grade_output.get("tests_failed", 0)
                result.tests_errored = grade_output.get("tests_errored", 0)
                if result.resolved:
                    result.failure_category = FailureCategory.SUCCESS
            except Exception as e:
                result.resolved = False
                result.failure_category = FailureCategory.ENVIRONMENT_FAILURE
                result.failure_reason = str(e)
        return results

    # ── Docker harness (full SWE-bench) ───────────────────────────────

    def _grade_docker(
        self, instance: LongContextInstance, model_patch: str
    ) -> dict[str, Any]:
        """Run the full SWE-bench Docker evaluation pipeline."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", delete=False
        ) as pred_file:
            prediction = instance.to_prediction_entry(model_patch, "gemini-cli")
            pred_file.write(json.dumps(prediction) + "\n")
            pred_path = pred_file.name

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", delete=False
        ) as inst_file:
            inst_file.write(json.dumps(instance.to_swebench_dict()) + "\n")
            inst_path = inst_file.name

        cmd = [
            "python", "-m", "swebench.harness.run_evaluation",
            "--dataset_name", inst_path,
            "--predictions_path", pred_path,
            "--max_workers", str(self._max_workers),
            "--run_id", instance.instance_id,
        ]

        try:
            result = subprocess.run(
                cmd,
                cwd=self._swebench_path,
                capture_output=True,
                text=True,
                timeout=self._timeout,
            )
            return self._parse_harness_output(result.stdout, instance.instance_id)
        except subprocess.TimeoutExpired:
            return {"resolved": False, "error": "timeout"}

    # ── Local fallback (PoC mode) ─────────────────────────────────────

    def _grade_local(
        self,
        instance: LongContextInstance,
        model_patch: str,
        work_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Lightweight local grading: apply patch + run test command."""
        if not work_dir or not instance.test_cmd:
            return {"resolved": False, "error": "no work_dir or test_cmd"}

        apply_result = subprocess.run(
            ["git", "apply", "--check", "-"],
            input=model_patch,
            cwd=work_dir,
            capture_output=True,
            text=True,
        )
        if apply_result.returncode != 0:
            return {
                "resolved": False,
                "error": f"patch apply failed: {apply_result.stderr}",
            }

        subprocess.run(
            ["git", "apply", "-"],
            input=model_patch,
            cwd=work_dir,
            capture_output=True,
            text=True,
        )

        try:
            test_result = subprocess.run(
                instance.test_cmd.split(),
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=self._timeout,
            )
            resolved = test_result.returncode == 0
            return {
                "resolved": resolved,
                "tests_passed": test_result.stdout.count("PASSED") + test_result.stdout.count("passed"),
                "tests_failed": test_result.stdout.count("FAILED") + test_result.stdout.count("failed"),
                "tests_errored": test_result.stdout.count("ERROR") + test_result.stdout.count("error"),
                "output": test_result.stdout[-2000:],
            }
        except subprocess.TimeoutExpired:
            return {"resolved": False, "error": "test timeout"}

    @staticmethod
    def _parse_harness_output(output: str, instance_id: str) -> dict[str, Any]:
        """Parse SWE-bench harness JSON output."""
        for line in output.split("\n"):
            try:
                data = json.loads(line)
                if isinstance(data, dict) and instance_id in str(data):
                    return {
                        "resolved": data.get(instance_id, {}).get("resolved", False),
                        "tests_passed": data.get(instance_id, {}).get("tests_passed", 0),
                        "tests_failed": data.get(instance_id, {}).get("tests_failed", 0),
                    }
            except json.JSONDecodeError:
                continue
        return {"resolved": False, "error": "could not parse harness output"}
