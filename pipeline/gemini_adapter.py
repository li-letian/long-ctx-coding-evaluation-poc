"""Adapter to feed LongContextInstance tasks into Gemini CLI.

Supports two evaluation modes:
- Agentic: Gemini CLI navigates the codebase using its full tool suite
- Direct patch: Single-shot prompt with full context (LongSWE-Bench style)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from schema.instance import LongContextInstance, EvalMode


AGENTIC_PROMPT_TEMPLATE = """\
You are working in a Git repository that has a bug. Here is the issue:

{problem_statement}

Your task is to fix this bug by modifying the repository files. Use the available \
tools to navigate the codebase, understand the problem, and apply the fix.

After fixing the bug, run the tests to verify: {test_cmd}

Important:
- Read relevant files to understand the codebase structure first
- Trace the dependency chain to find all files that need changes
- Make minimal, targeted changes
- Run tests to verify your fix works
"""

DIRECT_PATCH_PROMPT_TEMPLATE = """\
You will be provided with a partial code base and an issue statement explaining a \
problem to resolve.

<issue>
{problem_statement}
</issue>

<code>
{code_context}
</code>

Generate a single unified diff patch that fixes this issue. The patch should be \
directly applicable via `git apply`. Respond with only the patch in the following format:

<patch>
--- a/file.py
+++ b/file.py
@@ -line,count +line,count @@
 context
-removed
+added
</patch>
"""


class GeminiCLIAdapter:
    """Prepare and execute Gemini CLI runs on benchmark instances."""

    def __init__(
        self,
        gemini_cli_path: str | Path = "gemini",
        workspace_root: Path | None = None,
        timeout: int = 300,
    ) -> None:
        self._cli_path = str(gemini_cli_path)
        self._workspace_root = workspace_root or Path(tempfile.mkdtemp(prefix="lce_"))
        self._timeout = timeout

    def prepare_workspace(
        self,
        instance: LongContextInstance,
        clone_url: str | None = None,
    ) -> Path:
        """Clone the repo at base_commit and prepare the workspace."""
        work_dir = self._workspace_root / instance.instance_id
        work_dir.mkdir(parents=True, exist_ok=True)

        if clone_url:
            subprocess.run(
                ["git", "clone", "--quiet", clone_url, str(work_dir)],
                check=True, timeout=120,
            )
            subprocess.run(
                ["git", "checkout", instance.base_commit],
                cwd=work_dir, check=True, timeout=30,
            )
        return work_dir

    def build_prompt(
        self,
        instance: LongContextInstance,
        mode: EvalMode,
        file_contents: dict[str, str] | None = None,
    ) -> str:
        """Build the evaluation prompt for the given mode."""
        if mode == EvalMode.AGENTIC:
            return AGENTIC_PROMPT_TEMPLATE.format(
                problem_statement=instance.problem_statement,
                test_cmd=instance.test_cmd or "the project's test suite",
            )
        else:
            code_ctx = ""
            if file_contents:
                code_ctx = "\n\n".join(
                    f"=== {path} ===\n{content}"
                    for path, content in file_contents.items()
                )
            return DIRECT_PATCH_PROMPT_TEMPLATE.format(
                problem_statement=instance.problem_statement,
                code_context=code_ctx,
            )

    def run_agentic(
        self,
        instance: LongContextInstance,
        work_dir: Path,
    ) -> dict[str, Any]:
        """Execute Gemini CLI in non-interactive mode on a prepared workspace."""
        prompt = self.build_prompt(instance, EvalMode.AGENTIC)

        activity_log = work_dir / ".gemini_activity.jsonl"
        env = {
            "GEMINI_CLI_ACTIVITY_LOG_TARGET": str(activity_log),
        }

        cmd = [
            self._cli_path,
            "--yolo",  # auto-approve tool calls
            "-p", prompt,
        ]

        try:
            result = subprocess.run(
                cmd,
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                env={**_get_env(), **env},
            )
            return {
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
                "activity_log": str(activity_log),
            }
        except subprocess.TimeoutExpired:
            return {
                "stdout": "",
                "stderr": "TIMEOUT",
                "returncode": -1,
                "activity_log": str(activity_log),
            }

    def extract_diff(self, work_dir: Path) -> str:
        """Extract the diff of changes made by the agent."""
        try:
            result = subprocess.run(
                ["git", "diff"],
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result.stdout
        except Exception:
            return ""

    def cleanup(self, instance_id: str) -> None:
        work_dir = self._workspace_root / instance_id
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)


def _get_env() -> dict[str, str]:
    """Get current environment variables (safe import)."""
    import os
    return dict(os.environ)
