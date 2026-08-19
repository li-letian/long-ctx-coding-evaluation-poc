"""Three-stage difficulty certification pipeline.

Stage 1 (Static): AST-based analysis — filter mechanical changes, compute coupling.
Stage 2 (Dynamic): LLM probing — test if task can be solved with partial context.
Stage 3 (Confirmation): Verify gold patch resolves the issue in a clean environment.
"""

from __future__ import annotations

import ast
import json
import random
import re
import math
from collections import deque, defaultdict
from pathlib import Path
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
        static = self._stage1_static(candidate, dep_graph, file_contents)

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
        self,
        candidate: PullRequestCandidate,
        dep_graph: DependencyGraph,
        file_contents: dict[str, str] | None = None,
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

        # Compute McCabe cyclomatic complexity for involved code files
        max_complexity = 1
        if file_contents:
            for filename, source in file_contents.items():
                # Skip test files from complexity scoring
                if "test" in filename.lower() or "spec" in filename.lower():
                    continue
                c = self._estimate_cyclomatic_complexity(source, filename)
                max_complexity = max(max_complexity, c)

        # 1. Compute Change Entropy (Code Churn Entropy)
        total_changes = sum(f.get("changes", f.get("additions", 0) + f.get("deletions", 0)) for f in code_files)
        change_entropy = 0.0
        if total_changes > 0:
            for f in code_files:
                changes = f.get("changes", f.get("additions", 0) + f.get("deletions", 0))
                if changes > 0:
                    p = changes / total_changes
                    change_entropy -= p * math.log2(p)

        # Helper to identify test files (broad coverage across languages)
        def is_test_file(path: str) -> bool:
            path_lower = path.lower()
            parts = Path(path).parts
            name = parts[-1] if parts else path
            name_lower = name.lower()
            # Directory-level signals
            if any(p.lower() in {"tests", "test", "specs", "spec", "__tests__"} for p in parts):
                return True
            # Filename-level patterns
            test_patterns = (
                "test_", "_test", "_tests", "tests_",
                ".test.", ".tests.", ".spec.", ".specs.",
                "_spec", "_specs", "_it", "_suite",
                "test", "tests", "spec", "specs",
            )
            if any(name_lower.startswith(p) or name_lower.endswith(p) for p in test_patterns):
                return True
            # CamelCase patterns: TestFoo.java, FooTest.java, FooTests.cs
            if re.search(r"(^|[^a-zA-Z0-9])(Test[A-Z]|.*Test(s)?)\.[a-zA-Z0-9]+$", name):
                return True
            return False

        # 2. Compute Dependency Graph Distance (undirected BFS from tests to touched files)
        test_files = {f["filename"] for f in candidate.files if is_test_file(f["filename"])}
        touched_files = {f["filename"] for f in code_files if not is_test_file(f["filename"])}
        if not touched_files and code_files:
            touched_files = {f["filename"] for f in code_files}

        # Build undirected graph adjacency list from dep_graph
        adj = defaultdict(list)
        for edge in dep_graph.edges:
            adj[edge.source].append(edge.target)
            adj[edge.target].append(edge.source)

        # Discover test files from graph nodes when the patch/test_patch does not
        # explicitly list them. This is common in benchmarks where the test patch
        # is absent or only names the failing tests abstractly.
        graph_nodes: set[str] = set(adj.keys())
        for edge in dep_graph.edges:
            graph_nodes.add(edge.source)
            graph_nodes.add(edge.target)
        test_files.update({node for node in graph_nodes if is_test_file(node)})

        # 2a. Parse explicit test paths from FAIL_TO_PASS when the test patch is
        # missing. Many synthetic benchmarks (SWE-gen, PolyBench, etc.) only list
        # the failing tests abstractly, but the JSON may still contain file paths.
        fail_to_pass = getattr(candidate, "fail_to_pass", "") or ""
        if fail_to_pass:
            try:
                ftps = json.loads(fail_to_pass)
                if isinstance(ftps, list):
                    for entry in ftps:
                        if isinstance(entry, str) and "/" in entry and "." in entry.split("/")[-1]:
                            test_files.add(entry)
            except Exception:
                pass

        graph_distance = -1
        if test_files and touched_files:
            queue = deque([(tf, 0) for tf in test_files])
            visited = set(test_files)
            while queue:
                curr, dist = queue.popleft()
                if curr in touched_files:
                    graph_distance = dist
                    break
                for neighbor in adj[curr]:
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append((neighbor, dist + 1))

        # 2b. Filename-based fallback for graph distance.
        # Many benchmarks only include the added lines of the test patch, so the
        # dependency analyzer cannot see the test file's imports. We fall back to
        # common test-file naming conventions (test_foo.py, foo_test.go, FooTest.java,
        # foo.spec.ts, ...) and assign a graph distance of 1 when a clear tested
        # counterpart exists in the touched files.
        if graph_distance == -1:
            fallback_distance = self._filename_based_graph_distance(test_files, touched_files)
            if fallback_distance is not None:
                graph_distance = fallback_distance

        # 3. Compute Afferent/Efferent Coupling for the touched files in patch
        afferent_set = set()
        efferent_set = set()
        for edge in dep_graph.edges:
            if edge.source in touched_files and edge.target not in touched_files:
                efferent_set.add(edge.target)
            if edge.target in touched_files and edge.source not in touched_files:
                afferent_set.add(edge.source)
        afferent_coupling = len(afferent_set)
        efferent_coupling = len(efferent_set)

        reasoning_parts = []
        if files_touched <= 1:
            reasoning_parts.append("Single-file change")
        if cross_module:
            reasoning_parts.append(f"Spans {len(dirs)} directories")
        if dep_graph.coupling_score > 0.3:
            reasoning_parts.append(f"High coupling ({dep_graph.coupling_score:.2f})")
        if max_complexity > 5:
            reasoning_parts.append(f"High complexity ({max_complexity})")
        if graph_distance != -1:
            reasoning_parts.append(f"Graph distance ({graph_distance})")
        if afferent_coupling > 0 or efferent_coupling > 0:
            reasoning_parts.append(f"Coupling (Ca={afferent_coupling}, Ce={efferent_coupling})")
        if change_entropy > 0.5:
            reasoning_parts.append(f"Entropy ({change_entropy:.2f})")

        return StaticAnalysisResult(
            files_touched=files_touched,
            cross_module_changes=cross_module,
            import_chain_depth=dep_graph.max_depth,
            coupling_score=dep_graph.coupling_score,
            cyclomatic_complexity=max_complexity,
            graph_distance=graph_distance,
            afferent_coupling=afferent_coupling,
            efferent_coupling=efferent_coupling,
            change_entropy=change_entropy,
            is_mechanical=is_mechanical,
            reasoning="; ".join(reasoning_parts) if reasoning_parts else "Standard change",
        )

    @staticmethod
    def _filename_based_graph_distance(test_files: set[str], touched_files: set[str]) -> int | None:
        """Fallback graph distance using common test-file naming conventions.

        Returns 1 if a touched file has a conventional test counterpart in
        test_files, and None otherwise. This compensates for cases where the
        test patch only contains added lines and the dependency analyzer cannot
        reconstruct the test file's imports.
        """

        def _base_name(path: str) -> str:
            """Filename without directory and extension."""
            return Path(path).stem

        def _normalize(name: str) -> str:
            return re.sub(r"[^a-z0-9]+", "", name.lower())

        touched_bases = {f: _normalize(_base_name(f)) for f in touched_files}
        test_bases = {f: _normalize(_base_name(f)) for f in test_files}

        for tf, tbase in test_bases.items():
            # Common prefixes/suffixes: test_foo, foo_test, foo_spec, foo_tests,
            # TestFoo, FooTest, FooTests, FooSpec, foo.it, etc.
            stripped = tbase
            for prefix in ("test", "tests", "spec"):
                if stripped.startswith(prefix):
                    stripped = stripped[len(prefix):]
                    break
            for suffix in ("test", "tests", "spec", "it", "suite"):
                if stripped.endswith(suffix):
                    stripped = stripped[:-len(suffix)]
                    break
            if not stripped:
                continue

            for touched, tchbase in touched_bases.items():
                # Direct basename match after stripping test markers
                if stripped == tchbase:
                    return 1
                # Directory-basename match: tests/test_foo.py -> foo.py
                if tchbase.endswith(stripped) or stripped.endswith(tchbase):
                    return 1

        return None

    @staticmethod
    def _estimate_cyclomatic_complexity(code: str, filepath: str) -> int:
        """Estimate McCabe cyclomatic complexity for Python/JS/TS."""
        if not code.strip():
            return 1

        # Python AST-based complexity
        if filepath.endswith((".py", ".pyi")):
            try:
                tree = ast.parse(code)
                complexity = 1
                for node in ast.walk(tree):
                    if isinstance(node, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.With)):
                        complexity += 1
                    elif isinstance(node, ast.BoolOp):
                        complexity += len(node.values) - 1
                    elif isinstance(node, ast.comprehension):
                        complexity += 1
                return complexity
            except SyntaxError:
                pass

        # Heuristic regex-based complexity for JS/TS/Go/Rust/Java/C++
        patterns = [
            r"\bif\b", r"\bfor\b", r"\bwhile\b", r"\bcatch\b", r"\bcase\b",
            r"\&\&", r"\|\|", r"\?"
        ]
        complexity = 1
        for pat in patterns:
            complexity += len(re.findall(pat, code))
        return max(1, complexity)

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
        static_score = 0.0
        if static.cross_module_changes:
            static_score += 0.10
        static_score += min(0.10, static.coupling_score * 0.10)
        static_score += min(0.05, static.files_touched * 0.01)
        
        # New static difficulty factors:
        # 1. Graph Distance (deep reasoning chain between tests and fix): up to 0.05
        if static.graph_distance >= 3:
            static_score += 0.05
        elif static.graph_distance == 2:
            static_score += 0.03
            
        # 2. Change Entropy (diff scatteredness): up to 0.05
        static_score += min(0.05, static.change_entropy * 0.03)
        
        # 3. Efferent Coupling (number of external dependencies model has to read): up to 0.05
        static_score += min(0.05, static.efferent_coupling * 0.005)

        score += min(0.40, static_score)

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


def get_llm_fn_from_env() -> Callable[[str], str] | None:
    """Construct an LLM probe function based on environment variables.

    Supports any OpenAI-compatible endpoint (Ollama, vLLM, DeepSeek, etc.).
    Requires LLM_API_BASE and LLM_MODEL env vars to be set.
    """
    import os
    import httpx

    api_base = os.environ.get("LLM_API_BASE")
    api_key = os.environ.get("LLM_API_KEY", "dummy")
    model = os.environ.get("LLM_MODEL")

    if not api_base or not model:
        return None

    def openai_compatible_probe(prompt: str) -> str:
        url = f"{api_base.rstrip('/')}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.0,
            "max_tokens": 1024
        }
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=60.0)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            print(f"LLM request failed: {e}")
            return "INSUFFICIENT_CONTEXT"

    return openai_compatible_probe
