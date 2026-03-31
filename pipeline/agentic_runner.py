"""Orchestrate end-to-end agentic evaluation runs on benchmark instances."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from schema.instance import (
    LongContextInstance,
    EvalMode,
    EvalResult,
    FailureCategory,
    AgentTrajectory,
    ToolCall,
)
from .gemini_adapter import GeminiCLIAdapter


class AgenticRunner:
    """Run Gemini CLI on a set of benchmark instances and collect results."""

    def __init__(
        self,
        adapter: GeminiCLIAdapter,
        output_dir: Path,
        model_name: str = "gemini-2.5-pro",
    ) -> None:
        self._adapter = adapter
        self._output_dir = output_dir
        self._model_name = model_name
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def run_instance(
        self,
        instance: LongContextInstance,
        clone_url: str | None = None,
    ) -> EvalResult:
        """Run a single instance through the agentic pipeline."""
        start = time.time()

        work_dir = self._adapter.prepare_workspace(instance, clone_url)

        run_output = self._adapter.run_agentic(instance, work_dir)

        model_patch = self._adapter.extract_diff(work_dir)

        trajectory = self._parse_trajectory(
            instance.instance_id,
            run_output.get("activity_log", ""),
        )

        duration = time.time() - start

        result = EvalResult(
            instance_id=instance.instance_id,
            model_name=self._model_name,
            eval_mode=EvalMode.AGENTIC,
            resolved=False,
            model_patch=model_patch,
            failure_category=FailureCategory.SUCCESS if model_patch else FailureCategory.CONTEXT_SELECTION,
            trajectory=trajectory,
            duration_seconds=duration,
        )

        self._save_result(result, run_output)
        return result

    def run_batch(
        self,
        instances: list[LongContextInstance],
        clone_urls: dict[str, str] | None = None,
    ) -> list[EvalResult]:
        """Run all instances sequentially and collect results."""
        results = []
        for inst in instances:
            url = (clone_urls or {}).get(inst.repo)
            try:
                result = self.run_instance(inst, clone_url=url)
            except Exception as e:
                result = EvalResult(
                    instance_id=inst.instance_id,
                    model_name=self._model_name,
                    eval_mode=EvalMode.AGENTIC,
                    resolved=False,
                    failure_category=FailureCategory.ENVIRONMENT_FAILURE,
                    failure_reason=str(e),
                )
            results.append(result)
        return results

    def _parse_trajectory(
        self, instance_id: str, activity_log_path: str
    ) -> AgentTrajectory:
        """Parse Gemini CLI activity log into an AgentTrajectory."""
        trajectory = AgentTrajectory(instance_id=instance_id)
        log_path = Path(activity_log_path)
        if not log_path.exists():
            return trajectory

        try:
            lines = log_path.read_text().strip().split("\n")
            for line in lines:
                if not line.strip():
                    continue
                entry = json.loads(line)
                if entry.get("type") == "tool_call":
                    tc = ToolCall(
                        tool_name=entry.get("tool_name", ""),
                        arguments=entry.get("arguments", {}),
                        result_summary=str(entry.get("result", ""))[:200],
                        timestamp=entry.get("timestamp", ""),
                    )
                    trajectory.tool_calls.append(tc)

                    if tc.tool_name in ("read_file", "read_many_files"):
                        path = tc.arguments.get("path", "")
                        if path and path not in trajectory.files_read:
                            trajectory.files_read.append(path)
                    elif tc.tool_name in ("replace", "write_file"):
                        path = tc.arguments.get("path", tc.arguments.get("file_path", ""))
                        if path and path not in trajectory.files_edited:
                            trajectory.files_edited.append(path)
                    elif tc.tool_name == "run_shell_command":
                        cmd = tc.arguments.get("command", "")
                        if cmd:
                            trajectory.shell_commands.append(cmd)

            trajectory.total_turns = len(trajectory.tool_calls)
        except Exception:
            pass

        return trajectory

    def _save_result(self, result: EvalResult, run_output: dict[str, Any]) -> None:
        """Persist result and raw output to disk."""
        result_path = self._output_dir / f"{result.instance_id}.json"
        result_path.write_text(result.model_dump_json(indent=2) + "\n")

        raw_path = self._output_dir / f"{result.instance_id}.raw.json"
        raw_path.write_text(json.dumps({
            "stdout": run_output.get("stdout", ""),
            "stderr": run_output.get("stderr", ""),
            "returncode": run_output.get("returncode", -1),
        }, indent=2) + "\n")
