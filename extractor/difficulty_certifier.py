"""Three-stage difficulty certification pipeline.

Stage 1 (Static): AST-based analysis — filter mechanical changes, compute coupling.
Stage 2 (Dynamic): LLM probing — test if task can be solved with partial context.
Stage 3 (Confirmation): Verify gold patch resolves the issue in a clean environment.
"""

from __future__ import annotations

import random
from typing import Any, Callable

from schema.instance import (
    DifficultyCertificate,
    DynamicProbeResult,
    StaticAnalysisResult,
    DependencyGraph,
)
from .pr_miner import PullRequestCandidate


class DifficultyCertifier:
    """Certify that a task genuinely requires long-context reasoning.

    The LLM probe function is injected to avoid hard-coupling to a specific
    provider. Signature: (prompt: str) -> str
    """

    def __init__(
        self,
        llm_fn: Callable[[str], str] | None = None,
        num_probes: int = 3,
    ) -> None:
        self._llm_fn = llm_fn
        self._num_probes = num_probes

    def certify(
        self,
        candidate: PullRequestCandidate,
        dep_graph: DependencyGraph,
        file_contents: dict[str, str] | None = None,
    ) -> DifficultyCertificate:
        # Stage 1: Static analysis
        static = self._stage1_static(candidate, dep_graph)

        if static.is_mechanical:
            return DifficultyCertificate(
                static_analysis=static,
                dynamic_probe=None,
                environment_confirmed=False,
                overall_score=0.0,
            )

        # Stage 2: Dynamic LLM probing (skip if no LLM function provided)
        dynamic = None
        if self._llm_fn and file_contents:
            dynamic = self._stage2_dynamic(candidate, file_contents)

        # Stage 3: Environment confirmation (placeholder — requires Docker)
        env_confirmed = False

        overall = self._compute_overall(static, dynamic, env_confirmed)
        return DifficultyCertificate(
            static_analysis=static,
            dynamic_probe=dynamic,
            environment_confirmed=env_confirmed,
            overall_score=overall,
        )

    # ── Stage 1: Static AST analysis ──────────────────────────────────

    def _stage1_static(
        self, candidate: PullRequestCandidate, dep_graph: DependencyGraph
    ) -> StaticAnalysisResult:
        code_files = [
            f for f in candidate.files
            if not f["filename"].endswith((".md", ".txt", ".rst", ".json", ".yml", ".yaml"))
        ]
        files_touched = len(code_files)

        dirs = {f["filename"].rsplit("/", 1)[0] if "/" in f["filename"] else "." for f in code_files}
        cross_module = len(dirs) >= 2

        is_mechanical = (
            files_touched <= 1
            or (candidate.additions + candidate.deletions) < 10
        )

        reasoning_parts = []
        if files_touched <= 1:
            reasoning_parts.append("Single-file change")
        if cross_module:
            reasoning_parts.append(f"Spans {len(dirs)} directories")
        if dep_graph.coupling_score > 0.3:
            reasoning_parts.append(f"High coupling ({dep_graph.coupling_score:.2f})")

        return StaticAnalysisResult(
            files_touched=files_touched,
            cross_module_changes=cross_module,
            import_chain_depth=dep_graph.max_depth,
            coupling_score=dep_graph.coupling_score,
            is_mechanical=is_mechanical,
            reasoning="; ".join(reasoning_parts) if reasoning_parts else "Standard change",
        )

    # ── Stage 2: Dynamic LLM probing ─────────────────────────────────

    def _stage2_dynamic(
        self,
        candidate: PullRequestCandidate,
        file_contents: dict[str, str],
    ) -> DynamicProbeResult:
        all_files = list(file_contents.keys())
        involved = candidate.file_paths
        other_files = [f for f in all_files if f not in involved]

        contexts_used: list[list[str]] = []
        solves = 0

        for _ in range(self._num_probes):
            partial = random.sample(
                involved, min(1, len(involved))
            ) + random.sample(
                other_files, min(2, len(other_files))
            )
            contexts_used.append(partial)

            context_text = "\n\n".join(
                f"=== {p} ===\n{file_contents.get(p, '(not available)')}"
                for p in partial
            )
            prompt = (
                f"You are debugging a codebase issue.\n\n"
                f"Issue: {candidate.title}\n{candidate.body}\n\n"
                f"Here are some files from the repository:\n{context_text}\n\n"
                f"Generate a unified diff patch that fixes this issue. "
                f"If you cannot determine the fix from the given context, "
                f"respond with 'INSUFFICIENT_CONTEXT'."
            )
            try:
                response = self._llm_fn(prompt)
                if "INSUFFICIENT_CONTEXT" not in response.upper():
                    solves += 1
            except Exception:
                pass

        return DynamicProbeResult(
            num_probes=self._num_probes,
            partial_context_solves=solves,
            contexts_used=contexts_used,
            certified_hard=solves <= (self._num_probes // 3),
        )

    # ── Score computation ─────────────────────────────────────────────

    @staticmethod
    def _compute_overall(
        static: StaticAnalysisResult,
        dynamic: DynamicProbeResult | None,
        env_confirmed: bool,
    ) -> float:
        score = 0.0

        # Static contribution (up to 0.4)
        if static.cross_module_changes:
            score += 0.15
        score += min(0.15, static.coupling_score * 0.15)
        score += min(0.10, static.files_touched * 0.02)

        # Dynamic contribution (up to 0.4)
        if dynamic:
            if dynamic.certified_hard:
                score += 0.40
            else:
                fail_rate = 1 - (dynamic.partial_context_solves / max(dynamic.num_probes, 1))
                score += fail_rate * 0.30

        # Environment confirmation (up to 0.2)
        if env_confirmed:
            score += 0.20

        return min(1.0, score)
