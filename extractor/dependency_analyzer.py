"""Static dependency analysis: build import/call graphs and compute coupling scores.

Supports Python and TypeScript/JavaScript. Extensible to other languages via
the LanguageAnalyzer protocol.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Protocol

from schema.instance import DependencyEdge, DependencyGraph


class LanguageAnalyzer(Protocol):
    """Protocol for language-specific import/dependency extraction."""
    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]: ...


class PythonAnalyzer:
    """Extract import dependencies from Python source files."""

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return edges

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = self._module_to_path(alias.name)
                    if target:
                        edges.append(DependencyEdge(
                            source=file_path, target=target,
                            relation="import", symbols=[alias.name],
                        ))
            elif isinstance(node, ast.ImportFrom):
                target = self._resolve_import_from(file_path, node)
                if target:
                    symbols = [a.name for a in (node.names or [])]
                    edges.append(DependencyEdge(
                        source=file_path, target=target,
                        relation="import", symbols=symbols,
                    ))
        return edges

    @staticmethod
    def _module_to_path(module: str) -> str:
        return module.replace(".", "/") + ".py"

    @staticmethod
    def _resolve_import_from(file_path: str, node: ast.ImportFrom) -> str | None:
        """Resolve absolute and relative ``from ... import ...`` targets."""
        if not node.level:
            return PythonAnalyzer._module_to_path(node.module) if node.module else None

        parts = file_path.replace("\\", "/").split("/")
        dir_parts = parts[:-1]
        if node.level > len(dir_parts):
            return None

        steps_up = node.level - 1
        base_dir = dir_parts[:-steps_up] if steps_up else dir_parts
        if node.module:
            base_dir.extend(node.module.split("."))
        elif not base_dir:
            return None
        else:
            return "/".join(base_dir + ["__init__.py"])

        return "/".join(base_dir) + ".py"


class TypeScriptAnalyzer:
    """Extract import dependencies from TypeScript/JavaScript source files."""

    _IMPORT_RE = re.compile(
        r"""(?:import|export)\s+"""
        r"""(?:(?:\{[^}]*\}|[\w*]+|\*\s+as\s+\w+)\s+from\s+)?"""
        r"""['"]([^'"]+)['"]""",
        re.MULTILINE,
    )
    _REQUIRE_RE = re.compile(r"""require\s*\(\s*['"]([^'"]+)['"]\s*\)""")

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()

        for pattern in (self._IMPORT_RE, self._REQUIRE_RE):
            for m in pattern.finditer(source):
                target = m.group(1)
                if target.startswith(".") and target not in seen:
                    seen.add(target)
                    resolved = self._resolve_relative(file_path, target)
                    edges.append(DependencyEdge(
                        source=file_path, target=resolved,
                        relation="import", symbols=[],
                    ))
        return edges

    @staticmethod
    def _resolve_relative(from_file: str, import_path: str) -> str:
        from_dir = str(Path(from_file).parent)
        resolved = str(Path(from_dir) / import_path)
        if not any(resolved.endswith(ext) for ext in (".ts", ".tsx", ".js", ".jsx")):
            resolved += ".ts"
        return resolved.replace("\\", "/")


_ANALYZERS: dict[str, LanguageAnalyzer] = {
    ".py": PythonAnalyzer(),
    ".ts": TypeScriptAnalyzer(),
    ".tsx": TypeScriptAnalyzer(),
    ".js": TypeScriptAnalyzer(),
    ".jsx": TypeScriptAnalyzer(),
}


class DependencyAnalyzer:
    """Build a cross-file dependency graph from a set of source files.

    In PoC mode, operates on file contents provided as a dict (no repo clone needed).
    In full mode, can walk a local checkout.
    """

    def analyze_files(self, file_contents: dict[str, str]) -> DependencyGraph:
        """Analyze a mapping of {relative_path: source_code}."""
        all_edges: list[DependencyEdge] = []
        for path, source in file_contents.items():
            ext = Path(path).suffix.lower()
            analyzer = _ANALYZERS.get(ext)
            if analyzer:
                all_edges.extend(analyzer.extract_edges(path, source))

        involved_files = set()
        for e in all_edges:
            involved_files.add(e.source)
            involved_files.add(e.target)

        max_depth = self._compute_max_depth(all_edges)
        coupling = self._compute_coupling(all_edges, len(file_contents))

        return DependencyGraph(
            edges=all_edges,
            num_modules=len(involved_files),
            max_depth=max_depth,
            coupling_score=coupling,
        )

    def analyze_local_repo(self, repo_root: Path, file_paths: list[str]) -> DependencyGraph:
        """Analyze files from a local checkout."""
        contents: dict[str, str] = {}
        for rel_path in file_paths:
            full = repo_root / rel_path
            if full.is_file():
                try:
                    contents[rel_path] = full.read_text(errors="replace")
                except Exception:
                    pass
        return self.analyze_files(contents)

    @staticmethod
    def _compute_max_depth(edges: list[DependencyEdge]) -> int:
        """BFS to find the longest dependency chain."""
        adj: dict[str, list[str]] = {}
        for e in edges:
            adj.setdefault(e.source, []).append(e.target)

        max_d = 0
        for start in adj:
            visited: set[str] = set()
            queue = [(start, 0)]
            while queue:
                node, depth = queue.pop(0)
                if node in visited:
                    continue
                visited.add(node)
                max_d = max(max_d, depth)
                for nbr in adj.get(node, []):
                    if nbr not in visited:
                        queue.append((nbr, depth + 1))
        return max_d

    @staticmethod
    def _compute_coupling(edges: list[DependencyEdge], num_files: int) -> float:
        """Coupling = unique cross-file edges / (num_files * (num_files - 1) / 2)."""
        if num_files < 2:
            return 0.0
        unique_pairs = {(e.source, e.target) for e in edges if e.source != e.target}
        max_possible = num_files * (num_files - 1) / 2
        return min(1.0, len(unique_pairs) / max_possible)
