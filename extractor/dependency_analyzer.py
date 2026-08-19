"""Static dependency analysis: build import/call graphs and compute coupling scores.

Supports Python and TypeScript/JavaScript. Extensible to other languages via
the LanguageAnalyzer protocol.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any, Protocol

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
        """Return module path without extension so resolver can try .py and __init__.py."""
        return module.replace(".", "/")

    @staticmethod
    def _resolve_import_from(file_path: str, node: ast.ImportFrom) -> str | None:
        """Resolve absolute and relative ImportFrom targets to a module path."""
        module = node.module or ""
        level = node.level or 0

        if level == 0:
            # Absolute import: package.module -> package/module
            return PythonAnalyzer._module_to_path(module)

        # Relative import: walk up from the current file's directory.
        # level=1 means same package, level=2 means parent package, etc.
        parts = file_path.replace("\\", "/").split("/")
        dir_parts = parts[:-1]  # drop filename
        steps_up = level - 1
        if steps_up > 0:
            if len(dir_parts) < steps_up:
                return None
            base_dir = dir_parts[:-steps_up]
        else:
            base_dir = dir_parts

        if module:
            base_dir = base_dir + module.split(".")
        return "/".join(base_dir) if base_dir else None


class TypeScriptAnalyzer:
    """Extract import dependencies from TypeScript/JavaScript source files."""

    # ES module import/export forms, including side-effect imports and re-exports.
    _IMPORT_RE = re.compile(
        r"""(?:import|export)\s+"""
        r"""(?:(?:\{[^}]*\}|[\w*]+|\*\s+as\s+\w+)\s+from\s+)?"""
        r"""['"]([^'"]+)['"]""",
        re.MULTILINE,
    )
    _REQUIRE_RE = re.compile(r"""require\s*\(\s*['"]([^'"]+)['"]\s*\)""")
    # Dynamic import("...")
    _DYNAMIC_IMPORT_RE = re.compile(r"""import\s*\(\s*['"]([^'"]+)['"]\s*\)""")
    # TypeScript import x = require("...")
    _TS_IMPORT_REQUIRE_RE = re.compile(
        r"""import\s+[\w\s{},*]+\s*=\s*require\s*\(\s*['"]([^'"]+)['"]\s*\)"""
    )

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()

        for pattern in (
            self._IMPORT_RE,
            self._REQUIRE_RE,
            self._DYNAMIC_IMPORT_RE,
            self._TS_IMPORT_REQUIRE_RE,
        ):
            for m in pattern.finditer(source):
                raw_target = m.group(1)
                if raw_target in seen:
                    continue
                seen.add(raw_target)
                # Defer external-package filtering to the resolver so that
                # monorepo aliases and workspace packages get a chance to map
                # to local files. Keep the raw import string as a symbol.
                edges.append(DependencyEdge(
                    source=file_path, target=raw_target,
                    relation="import", symbols=[raw_target],
                ))
        return edges

    @staticmethod
    def _looks_like_external_package(target: str) -> bool:
        """Heuristic: bare 'react' or 'lodash/debounce' are external npm packages."""
        # Relative imports are never external
        if target.startswith("."):
            return False
        # Single-segment names like 'react', 'fs', 'path' are almost always external
        if "/" not in target and "\\" not in target:
            return True
        # Scoped npm packages (@org/pkg) are external unless they look like repo paths
        if target.startswith("@"):
            return True
        return False

    @staticmethod
    def _resolve_relative(from_file: str, import_path: str) -> str:
        import os
        from_dir = str(Path(from_file).parent)
        resolved = os.path.normpath(str(Path(from_dir) / import_path)).replace("\\", "/")
        if not any(resolved.endswith(ext) for ext in (".ts", ".tsx", ".js", ".jsx")):
            # Prefer the source file's own extension when resolving extensionless imports
            from_ext = Path(from_file).suffix.lower()
            if from_ext in (".js", ".jsx"):
                resolved += ".js"
            else:
                resolved += ".ts"
        return resolved


class GoAnalyzer:
    """Extract import dependencies from Go source files."""

    _IMPORT_RE = re.compile(r'^\s*import\s+(?:\w+\s+)?"([^"]+)"', re.MULTILINE)
    _IMPORT_BLOCK_RE = re.compile(r'^\s*import\s*\((.*?)\)', re.MULTILINE | re.DOTALL)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()

        for m in self._IMPORT_RE.finditer(source):
            target = m.group(1)
            if target and target not in seen:
                seen.add(target)
                edges.append(DependencyEdge(
                    source=file_path, target=target,
                    relation="import", symbols=[target],
                ))

        for m in self._IMPORT_BLOCK_RE.finditer(source):
            block = m.group(1)
            for line in block.splitlines():
                line = line.strip()
                if line.startswith('"') and line.endswith('"'):
                    target = line[1:-1]
                    if target and target not in seen:
                        seen.add(target)
                        edges.append(DependencyEdge(
                            source=file_path, target=target,
                            relation="import", symbols=[target],
                        ))
        return edges


class RustAnalyzer:
    """Extract import/use dependencies from Rust source files.

    This is intentionally coarse: Rust's module system is complex and resolving
    external crates requires Cargo.toml parsing. We focus on local `mod` and
    intra-workspace `use` edges to get a plausible dependency graph for graph
    distance estimation.
    """

    _USE_RE = re.compile(r'^\s*use\s+([^;]+);', re.MULTILINE)
    _MOD_RE = re.compile(r'^\s*mod\s+(\w+)(?:\s*;|\s*\{)', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()

        for m in self._USE_RE.finditer(source):
            use_path = m.group(1).strip()
            # Strip leading crate:: if present, and trailing item names (structs, traits)
            parts = [p for p in use_path.split("::") if p not in ("self", "super")]
            if not parts:
                continue
            if parts[0] in ("std", "core", "alloc"):
                continue
            if parts[0] == "crate":
                parts = parts[1:]
            if not parts:
                continue
            # Heuristic: drop the last segment if it looks like a type/trait (PascalCase)
            # and keeping at least the module path.
            if len(parts) > 1 and parts[-1] and parts[-1][0].isupper():
                parts = parts[:-1]
            if not parts:
                continue
            target = "/".join(parts)
            if target not in seen:
                seen.add(target)
                edges.append(DependencyEdge(
                    source=file_path, target=target,
                    relation="import", symbols=[use_path],
                ))

        for m in self._MOD_RE.finditer(source):
            target = m.group(1)
            if target and target not in seen:
                seen.add(target)
                edges.append(DependencyEdge(
                    source=file_path, target=target,
                    relation="import", symbols=[target],
                ))
        return edges


class RubyAnalyzer:
    """Extract require/require_relative dependencies from Ruby source files."""

    _REQUIRE_RE = re.compile(r'^\s*require(?:_relative)?\s*\(?\s*["\']([^"\']+)["\']', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._REQUIRE_RE.finditer(source):
            target = m.group(1)
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[target],
            ))
        return edges


class PHPAnalyzer:
    """Extract use/require/include dependencies from PHP source files."""

    _USE_RE = re.compile(r'^\s*use\s+([^;]+);', re.MULTILINE)
    _INCLUDE_RE = re.compile(r'^\s*(?:require|include)(?:_once)?\s*\(?\s*["\']([^"\']+)["\']', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()

        for m in self._USE_RE.finditer(source):
            use_path = m.group(1).strip()
            # use Namespace\Class; -> Namespace/Class
            target = use_path.split("as")[0].strip().replace("\\", "/")
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[use_path],
            ))

        for m in self._INCLUDE_RE.finditer(source):
            target = m.group(1)
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[target],
            ))
        return edges


class CSharpAnalyzer:
    """Extract using dependencies from C# source files."""

    _USING_RE = re.compile(r'^\s*using\s+([^;]+);', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._USING_RE.finditer(source):
            using_path = m.group(1).strip()
            # using static Namespace.Type; -> Namespace.Type
            if using_path.lower().startswith("static "):
                using_path = using_path[7:].strip()
            # using Alias = Namespace.Type; -> Namespace.Type
            if "=" in using_path:
                using_path = using_path.split("=", 1)[1].strip()
            if not using_path or using_path in seen:
                continue
            seen.add(using_path)
            # Namespace.Type -> Namespace/Type
            target = using_path.replace(".", "/")
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[using_path],
            ))
        return edges


class KotlinAnalyzer:
    """Extract import dependencies from Kotlin source files."""

    _IMPORT_RE = re.compile(r'^\s*import\s+([^\n]+)', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            import_path = m.group(1).strip()
            # Remove inline comment
            if "//" in import_path:
                import_path = import_path.split("//", 1)[0].strip()
            # package.* wildcard -> package
            if import_path.endswith(".*"):
                import_path = import_path[:-2]
            # package.Class as Alias -> package.Class
            if " as " in import_path:
                import_path = import_path.split(" as ", 1)[0].strip()
            if not import_path or import_path in seen:
                continue
            seen.add(import_path)
            # package.Class -> package/Class
            target = import_path.replace(".", "/")
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[import_path],
            ))
        return edges


class CAnalyzer:
    """Extract #include dependencies from C source/header files."""

    _INCLUDE_RE = re.compile(r'^\s*#include\s+"([^"]+)"', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._INCLUDE_RE.finditer(source):
            target = m.group(1)
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[target],
            ))
        return edges


class CppAnalyzer(CAnalyzer):
    """Extract #include dependencies from C++ source/header files."""
    pass


class JavaAnalyzer:
    """Extract import dependencies from Java source files."""

    _IMPORT_RE = re.compile(r'^\s*import\s+([^;]+);', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            import_path = m.group(1).strip()
            # Ignore static imports and wildcard imports for graph distance
            if import_path.startswith("static "):
                import_path = import_path[7:].strip()
            if import_path.endswith(".*"):
                import_path = import_path[:-2]
            if not import_path or import_path in seen:
                continue
            seen.add(import_path)
            # package.Class -> package/Class
            target = import_path.replace(".", "/")
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[import_path],
            ))
        return edges


class HaskellAnalyzer:
    """Extract module dependencies from Haskell source files (.hs)."""

    # import Data.List
    # import qualified Data.Text as T
    # import Foo.Bar hiding (x)
    _IMPORT_RE = re.compile(
        r'^\s*import\s+(?:qualified\s+)?([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)',
        re.MULTILINE,
    )

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            target = m.group(1).replace(".", "/")
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[m.group(1)],
            ))
        return edges


class PureScriptAnalyzer:
    """Extract import dependencies from PureScript source files (.purs)."""

    # import Data.Array
    # import Prelude as P
    _IMPORT_RE = re.compile(
        r'^\s*import\s+([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)',
        re.MULTILINE,
    )

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            target = m.group(1).replace(".", "/")
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[m.group(1)],
            ))
        return edges


class ElixirAnalyzer:
    """Extract alias/import/require/use dependencies from Elixir (.ex/.exs)."""

    # alias MyApp.Module
    # alias MyApp.Module, as: M
    # import MyApp.Helper
    # require MyApp.Macro
    # use MyApp.Schema
    _DEPS_RE = re.compile(
        r'^\s*(?:alias|import|require|use)\s+([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)',
        re.MULTILINE,
    )

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._DEPS_RE.finditer(source):
            target = m.group(1).replace(".", "/")
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[m.group(1)],
            ))
        return edges


class OCamlAnalyzer:
    """Extract module/open dependencies from OCaml/Reason files (.ml/.mli/.re/.rei)."""

    # open Foo.Bar
    # module X = Foo.Bar
    # include Foo.Bar
    _OPEN_RE = re.compile(r'^\s*open\s+([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)', re.MULTILINE)
    _MODULE_RE = re.compile(r'^\s*module\s+\w+\s*=\s*([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)', re.MULTILINE)
    _INCLUDE_RE = re.compile(r'^\s*include\s+([A-Z][A-Za-z0-9_]*(?:\.[A-Z][A-Za-z0-9_]*)*)', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for pattern in (self._OPEN_RE, self._MODULE_RE, self._INCLUDE_RE):
            for m in pattern.finditer(source):
                target = m.group(1).replace(".", "/")
                if not target or target in seen:
                    continue
                seen.add(target)
                edges.append(DependencyEdge(
                    source=file_path, target=target,
                    relation="import", symbols=[m.group(1)],
                ))
        return edges


class ErlangAnalyzer:
    """Extract include dependencies from Erlang source files (.erl)."""

    # -include("file.hrl").
    # -include_lib("app/include/file.hrl").
    _INCLUDE_RE = re.compile(r'^\s*-include(?:_lib)?\s*\(\s*"([^"]+)"\s*\)', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._INCLUDE_RE.finditer(source):
            target = m.group(1)
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="include", symbols=[target],
            ))
        return edges


class ClojureAnalyzer:
    """Extract namespace dependencies from Clojure source files (.clj/.cljc)."""

    # (ns foo.bar (:require [baz.qux :as q]))
    # (:require '[foo.bar])
    # (require '[foo.bar :as f])
    _NS_REQUIRE_RE = re.compile(
        r'(?:\(:require\s+|\(require\s+|\[)([a-z][a-z0-9\-]*(?:\.[a-z][a-z0-9\-]*)*)',
        re.MULTILINE,
    )

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._NS_REQUIRE_RE.finditer(source):
            ns = m.group(1)
            target = ns.replace(".", "/")
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="require", symbols=[ns],
            ))
        return edges


class DartAnalyzer:
    """Extract import dependencies from Dart source files (.dart)."""

    _IMPORT_RE = re.compile(r'^\s*import\s+["\']([^"\']+)["\']', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            target = m.group(1)
            if not target or target.startswith("dart:") or target.startswith("package:"):
                # Keep local package: imports as they may resolve within the repo
                if target.startswith("package:") and "/" in target:
                    target = target.split("/", 1)[1]
                else:
                    continue
            if target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[m.group(1)],
            ))
        return edges


class SwiftAnalyzer:
    """Extract import dependencies from Swift source files (.swift)."""

    _IMPORT_RE = re.compile(r'^\s*import\s+([A-Za-z_][A-Za-z0-9_]*)', re.MULTILINE)

    def extract_edges(self, file_path: str, source: str) -> list[DependencyEdge]:
        edges: list[DependencyEdge] = []
        seen: set[str] = set()
        for m in self._IMPORT_RE.finditer(source):
            target = m.group(1)
            if not target or target in seen:
                continue
            seen.add(target)
            edges.append(DependencyEdge(
                source=file_path, target=target,
                relation="import", symbols=[target],
            ))
        return edges


_ANALYZERS: dict[str, LanguageAnalyzer] = {
    ".py": PythonAnalyzer(),
    ".ts": TypeScriptAnalyzer(),
    ".tsx": TypeScriptAnalyzer(),
    ".js": TypeScriptAnalyzer(),
    ".jsx": TypeScriptAnalyzer(),
    ".go": GoAnalyzer(),
    ".rs": RustAnalyzer(),
    ".rb": RubyAnalyzer(),
    ".php": PHPAnalyzer(),
    ".c": CAnalyzer(),
    ".h": CAnalyzer(),
    ".cpp": CppAnalyzer(),
    ".hpp": CppAnalyzer(),
    ".cc": CppAnalyzer(),
    ".java": JavaAnalyzer(),
    ".cs": CSharpAnalyzer(),
    ".kt": KotlinAnalyzer(),
    ".hs": HaskellAnalyzer(),
    ".lhs": HaskellAnalyzer(),
    ".purs": PureScriptAnalyzer(),
    ".ex": ElixirAnalyzer(),
    ".exs": ElixirAnalyzer(),
    ".ml": OCamlAnalyzer(),
    ".mli": OCamlAnalyzer(),
    ".re": OCamlAnalyzer(),
    ".rei": OCamlAnalyzer(),
    ".erl": ErlangAnalyzer(),
    ".clj": ClojureAnalyzer(),
    ".cljc": ClojureAnalyzer(),
    ".dart": DartAnalyzer(),
    ".swift": SwiftAnalyzer(),
}


class DependencyAnalyzer:
    """Build a cross-file dependency graph from a set of source files.

    In PoC mode, operates on file contents provided as a dict (no repo clone needed).
    In full mode, can walk a local checkout.
    """

    def __init__(self) -> None:
        self._repo_root: Path | None = None
        # List of TS/JS config contexts. Each is a dict with:
        #   path_mappings: list[(alias, [repo-root-relative replacements])]
        #   base_url: repo-root-relative baseUrl or None
        self._ts_configs: list[dict[str, Any]] = []
        # Monorepo workspace package names -> directory
        self._workspace_packages: dict[str, str] = {}

    def analyze_files(self, file_contents: dict[str, str]) -> DependencyGraph:
        """Analyze a mapping of {relative_path: source_code}."""
        all_edges: list[DependencyEdge] = []
        actual_files = set(file_contents.keys())

        for path, source in file_contents.items():
            ext = Path(path).suffix.lower()
            analyzer = _ANALYZERS.get(ext)
            if analyzer:
                raw_edges = analyzer.extract_edges(path, source)
                for edge in raw_edges:
                    resolved_target = self._resolve_target(edge.target, path, actual_files)
                    if resolved_target:
                        edge.target = resolved_target
                        all_edges.append(edge)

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

    @staticmethod
    def _load_jsonc(path: Path) -> dict[str, Any] | None:
        """Load a JSON-with-comments file (tsconfig/jsconfig style)."""
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return None

        # Strip comments while preserving string literals (so glob patterns like
        # "**/node_modules/**" are not mangled by naive block-comment regexes).
        out: list[str] = []
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch in ('"', "'"):
                # Preserve entire string literal, including escaped quotes.
                quote = ch
                out.append(ch)
                i += 1
                while i < n:
                    c = text[i]
                    out.append(c)
                    if c == "\\" and i + 1 < n:
                        out.append(text[i + 1])
                        i += 2
                        continue
                    if c == quote:
                        i += 1
                        break
                    i += 1
            elif ch == "/" and i + 1 < n:
                nxt = text[i + 1]
                if nxt == "/":
                    # Line comment: skip to end of line.
                    while i < n and text[i] != "\n":
                        i += 1
                elif nxt == "*":
                    # Block comment: skip to closing */.
                    i += 2
                    while i < n - 1:
                        if text[i] == "*" and text[i + 1] == "/":
                            i += 2
                            break
                        i += 1
                else:
                    out.append(ch)
                    i += 1
            else:
                out.append(ch)
                i += 1

        try:
            return json.loads("".join(out))
        except Exception:
            return None

    def _load_repo_context(self, repo_root: Path) -> None:
        """Load tsconfig/jsconfig path mappings and workspace package names."""
        self._repo_root = repo_root
        self._ts_configs = []
        self._workspace_packages = {}

        # 1. TypeScript / JavaScript path aliases from tsconfig/jsconfig files.
        #    Only keep configs that live in plausible source directories; build
        #    output configs often point back to dist/ and would pollute mappings.
        skip_dirs = {
            "node_modules", ".git", "dist", "build", "out", "coverage",
            ".tmp", "tmp", "__pycache__", "site-packages",
        }
        allowed_config_parents = {
            ".", "packages", "src", "apps", "lib", "libs", "tools", "modules",
            "projects", "components", "client", "server", "core", "shared",
        }

        config_files: list[Path] = []
        for config_name in ("tsconfig.json", "jsconfig.json"):
            for config_path in repo_root.rglob(config_name):
                rel_parts = config_path.relative_to(repo_root).parts
                if any(p in skip_dirs for p in rel_parts):
                    continue
                # Only accept configs whose immediate parent is a known source dir
                # or the repo root itself.
                if len(rel_parts) > 1 and rel_parts[0] not in allowed_config_parents:
                    continue
                config_files.append(config_path)
                if len(config_files) >= 30:
                    break

        def _is_build_output_path(path_str: str) -> bool:
            return any(p in {"dist", "build", "out", "node_modules", "coverage"} for p in path_str.split("/"))

        for config_path in config_files:
            cfg = self._load_jsonc(config_path)
            if cfg is None:
                continue
            compiler_options = cfg.get("compilerOptions", {})
            raw_paths = compiler_options.get("paths", {})
            if not isinstance(raw_paths, dict):
                raw_paths = {}
            base_url = compiler_options.get("baseUrl")

            config_dir = config_path.parent.relative_to(repo_root)

            # Resolve base_url to repo-root-relative
            resolved_base_url: str | None = None
            if base_url:
                base_path = config_dir / base_url
                try:
                    resolved_base_url = str(base_path.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
                except Exception:
                    resolved_base_url = base_url

            path_mappings: list[tuple[str, list[str]]] = []
            for alias, replacements in raw_paths.items():
                if not isinstance(replacements, list):
                    continue
                norm_alias = alias.rstrip("/*")
                norm_repls: list[str] = []
                for repl in replacements:
                    repl_clean = repl.rstrip("/*")
                    if _is_build_output_path(repl_clean):
                        continue
                    # Resolve replacement relative to config file dir (or baseUrl if not relative).
                    # Handle special values like "." or "" (map to config dir / baseUrl root).
                    if repl_clean in ("", "."):
                        if base_url:
                            repl_path = config_dir / base_url
                        else:
                            repl_path = config_dir
                    elif repl_clean.startswith("./") or repl_clean.startswith("../"):
                        repl_path = config_dir / repl_clean
                    elif base_url:
                        repl_path = config_dir / base_url / repl_clean
                    else:
                        norm_repls.append(repl_clean)
                        continue
                    try:
                        rr = str(repl_path.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
                        norm_repls.append(rr)
                    except Exception:
                        norm_repls.append(repl_clean)
                if norm_repls:
                    path_mappings.append((norm_alias, norm_repls))

            if path_mappings or resolved_base_url:
                self._ts_configs.append({
                    "path_mappings": path_mappings,
                    "base_url": resolved_base_url,
                })

        # 2. Monorepo workspace packages (package.json workspaces + lerna)
        workspaces: list[str] = []
        package_json = repo_root / "package.json"
        if package_json.is_file():
            try:
                pkg = json.loads(package_json.read_text(encoding="utf-8", errors="ignore"))
                ws = pkg.get("workspaces", [])
                if isinstance(ws, list):
                    workspaces.extend(ws)
                elif isinstance(ws, dict):
                    workspaces.extend(ws.get("packages", []))
            except Exception:
                pass
        lerna_json = repo_root / "lerna.json"
        if lerna_json.is_file():
            try:
                lerna = json.loads(lerna_json.read_text(encoding="utf-8", errors="ignore"))
                workspaces.extend(lerna.get("packages", []))
            except Exception:
                pass

        for ws_pattern in workspaces:
            # patterns like "packages/*" or "apps/*"
            if "*" not in ws_pattern:
                ws_dir = repo_root / ws_pattern
                if (ws_dir / "package.json").is_file():
                    self._register_workspace_package(ws_dir)
                continue
            base = repo_root / ws_pattern.split("*")[0]
            if base.is_dir():
                for sub in base.iterdir():
                    if sub.is_dir() and (sub / "package.json").is_file():
                        self._register_workspace_package(sub)

    def _register_workspace_package(self, pkg_dir: Path) -> None:
        """Register a workspace directory under its package.json name."""
        pkg_json = pkg_dir / "package.json"
        if not pkg_json.is_file():
            return
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            name = pkg.get("name")
            if name:
                rel = str(pkg_dir.relative_to(self._repo_root)).replace("\\", "/")
                self._workspace_packages[name] = rel
        except Exception:
            pass

    def _resolve_package_entry(self, pkg_dir: str) -> str | None:
        """Return the repo-root-relative entry file for a mapped package directory.

        Uses the 'source', 'module', then 'main' fields from package.json.
        """
        if self._repo_root is None:
            return None
        pkg_json = self._repo_root / pkg_dir / "package.json"
        if not pkg_json.is_file():
            return None
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            for field in ("source", "module", "main"):
                entry = pkg.get(field)
                if isinstance(entry, str) and entry:
                    entry_path = (self._repo_root / pkg_dir / entry).resolve()
                    if entry_path.is_file():
                        try:
                            return str(entry_path.relative_to(self._repo_root.resolve())).replace("\\", "/")
                        except Exception:
                            return None
        except Exception:
            pass
        return None

    def _apply_path_mappings(self, target: str) -> str | None:
        """Apply TS/JS path aliases, baseUrl, and workspace package mappings.

        Returns the mapped repo-root-relative path or None if the target should
        be treated as an unresolved external package.
        """
        if target.startswith("."):
            return target

        # 1. Workspace package mapping (e.g., @angular/core -> packages/core)
        for pkg_name, pkg_dir in self._workspace_packages.items():
            if target == pkg_name or target.startswith(pkg_name + "/"):
                suffix = target[len(pkg_name):].lstrip("/")
                return f"{pkg_dir}/{suffix}" if suffix else pkg_dir

        # 2. tsconfig/jsconfig paths (e.g., @/* -> src/*)
        for cfg in self._ts_configs:
            for alias, replacements in cfg["path_mappings"]:
                if target == alias or target.startswith(alias + "/"):
                    suffix = target[len(alias):].lstrip("/")
                    for repl in replacements:
                        mapped = f"{repl}/{suffix}" if suffix else repl
                        if not suffix:
                            # If the alias maps to a package directory, try to
                            # resolve its package.json entry point.
                            entry = self._resolve_package_entry(mapped)
                            if entry:
                                return entry
                        return mapped
            # 3. baseUrl: non-relative, non-package imports may be relative to baseUrl
            base_url = cfg.get("base_url")
            if base_url and "/" not in target.split("/")[0]:
                return f"{base_url}/{target}"

        # 4. Heuristic external-package filter. Single-segment names and scoped
        # npm packages that did NOT match a workspace are treated as external.
        if TypeScriptAnalyzer._looks_like_external_package(target):
            return None

        return target

    def _resolve_target(self, target: str, source_path: str, actual_files: set[str]) -> str | None:
        target = target.replace("\\", "/").strip("/")

        # Apply TS/JS path aliases / workspace mappings first.
        mapped = self._apply_path_mappings(target)
        if mapped is None:
            return None
        target = mapped

        # Resolve relative imports to absolute repo-relative paths.
        if target.startswith("."):
            target = TypeScriptAnalyzer._resolve_relative(source_path, target)

        # 1. Exact match
        if target in actual_files:
            return target

        # 2. Match with JS/TS extensions or index files
        base_target = target
        for ext in [".ts", ".tsx", ".js", ".jsx", ".py"]:
            if target.endswith(ext):
                base_target = target[:-len(ext)]
                break

        candidates = [
            base_target + ".js",
            base_target + ".ts",
            base_target + ".jsx",
            base_target + ".tsx",
            base_target + ".py",
            base_target + ".go",
            base_target + ".rs",
            base_target + ".rb",
            base_target + ".php",
            base_target + ".c",
            base_target + ".h",
            base_target + ".cpp",
            base_target + ".hpp",
            base_target + ".cc",
            base_target + ".java",
            base_target + ".cs",
            base_target + ".kt",
            base_target + ".hs",
            base_target + ".lhs",
            base_target + ".purs",
            base_target + ".ex",
            base_target + ".exs",
            base_target + ".ml",
            base_target + ".mli",
            base_target + ".re",
            base_target + ".rei",
            base_target + ".erl",
            base_target + ".clj",
            base_target + ".cljc",
            base_target + ".dart",
            base_target + ".swift",
            base_target + "/__init__.py",
            base_target + "/index.js",
            base_target + "/index.ts",
            base_target + "/index.jsx",
            base_target + "/index.tsx",
            base_target + "/index.php",
            base_target + "/mod.rs",
            # Common Python source-layout prefixes
            "src/" + base_target + ".py",
            "src/" + base_target + "/__init__.py",
            "lib/" + base_target + ".py",
            "lib/" + base_target + "/__init__.py",
            # Common JS/TS monorepo prefix
            "packages/" + base_target + ".js",
            "packages/" + base_target + ".ts",
            "packages/" + base_target + "/index.js",
            "packages/" + base_target + "/index.ts",
            # Rust crate/module layouts
            "src/" + base_target + ".rs",
            "src/" + base_target + "/mod.rs",
            # Go package layout
            base_target + "/main.go",
            # Ruby/PHP common layouts
            "lib/" + base_target + ".rb",
            "lib/" + base_target + ".php",
            "src/" + base_target + ".rb",
            "src/" + base_target + ".php",
            "app/" + base_target + ".rb",
            # Elixir standard layout
            "lib/" + base_target + ".ex",
            # Haskell standard layout
            "src/" + base_target + ".hs",
            "app/" + base_target + ".hs",
            # OCaml/Reason standard layout
            "src/" + base_target + ".ml",
            "src/" + base_target + ".re",
        ]
        for cand in candidates:
            if cand in actual_files:
                return cand

        # 3. Match absolute package paths against ending names (for python packages or absolute import layouts)
        for actual in actual_files:
            if actual == target or actual.endswith("/" + target):
                return actual
            if target.endswith(".py"):
                pkg_init = target[:-3] + "/__init__.py"
                if actual == pkg_init or actual.endswith("/" + pkg_init):
                    return actual

        # 4. Go/Rust coarse fallbacks
        source_ext = Path(source_path).suffix.lower()

        # Go: import paths often mirror the repo layout. Try suffix matching
        # against actual file paths, preferring the shortest match.
        if source_ext == ".go" and "/" in target:
            target_parts = target.split("/")
            # Candidate 1: exact suffix match of the import path.
            go_matches = [
                a for a in actual_files
                if a.endswith(".go") and any(
                    a.endswith("/" + "/".join(target_parts[i:])) or a == "/".join(target_parts[i:])
                    for i in range(len(target_parts))
                )
            ]
            if go_matches:
                return sorted(go_matches, key=lambda p: len(p))[0]
            # Candidate 2: last segment names the package directory.
            last_dir = target_parts[-1]
            go_matches = [a for a in actual_files if a.endswith(".go") and (f"/{last_dir}/" in a or a.startswith(last_dir + "/"))]
            if go_matches:
                return sorted(go_matches, key=lambda p: len(p))[0]

        # Rust: mod foo or use crate::foo -> foo.rs or foo/mod.rs relative to source file
        if source_ext == ".rs":
            source_dir = Path(source_path).parent.as_posix()
            rust_candidates = [
                f"{source_dir}/{target}.rs",
                f"{source_dir}/{target}/mod.rs",
                f"src/{target}.rs",
                f"src/{target}/mod.rs",
            ]
            for cand in rust_candidates:
                if cand in actual_files:
                    return cand

        # 5. Soft fallback: keep relative / workspace-mapped targets as synthetic
        # nodes so the graph still has edges for BFS depth estimation. External
        # bare packages are still dropped by _apply_path_mappings returning None.
        if target.startswith(("src/", "lib/", "packages/", "app/")) or "/" in target:
            return target

        return None

    def analyze_local_repo(self, repo_root: Path, file_paths: list[str]) -> DependencyGraph:
        """Analyze files from a local checkout."""
        self._load_repo_context(repo_root)
        contents: dict[str, str] = {}
        for rel_path in file_paths:
            full = repo_root / rel_path
            if full.is_file():
                try:
                    contents[rel_path] = full.read_text(errors="replace")
                except Exception:
                    pass
        return self.analyze_files(contents)

    def analyze_repo_directory(
        self,
        repo_root: Path,
        include_dirs: list[str] | None = None,
        exclude_dirs: set[str] | None = None,
        max_files: int = 50_000,
        include_files: set[str] | None = None,
    ) -> DependencyGraph:
        """Walk a local checkout and build a dependency graph over all source files.

        Args:
            repo_root: Path to repository root.
            include_dirs: If provided, only walk these top-level directories.
            exclude_dirs: Directory names to skip (e.g., node_modules, .git).
            max_files: Safety cap on number of files to analyze.
            include_files: Guaranteed files to analyze (e.g., patch files and
                likely test files). These are loaded first and do not count
                toward the cap until the cap would otherwise exclude them.
        """
        self._load_repo_context(repo_root)

        exclude_dirs = exclude_dirs or {
            ".git", "node_modules", "venv", "env", ".venv", ".pytest_cache",
            "__pycache__", "build", "dist", ".tox", "site-packages",
        }
        extensions = set(_ANALYZERS.keys())
        include_files = include_files or set()

        contents: dict[str, str] = {}

        # 0. Always include files explicitly required by the caller (e.g., patch
        #    files and heuristic test files) so small max_files caps do not drop
        #    the nodes relevant to graph-distance computation.
        for rel_path in include_files:
            if rel_path in contents:
                continue
            full = repo_root / rel_path
            if full.is_file() and full.suffix.lower() in extensions:
                try:
                    contents[rel_path] = full.read_text(errors="replace")
                except Exception:
                    pass

        include_dirs = include_dirs or ["."]
        reserved = len(contents)
        remaining_cap = max(max_files - reserved, 0)

        def _looks_like_test(path: str) -> bool:
            pl = path.lower()
            return (
                "test" in pl or "spec" in pl or
                pl.endswith(("_test.py", ".test.ts", ".test.js", ".spec.ts", ".spec.js"))
            )

        for rel_include in include_dirs:
            start = repo_root / rel_include
            if not start.is_dir():
                continue
            for entry in start.rglob("*"):
                if not entry.is_file():
                    continue
                parts = entry.relative_to(repo_root).parts
                if any(p in exclude_dirs for p in parts):
                    continue
                rel_path = str(entry.relative_to(repo_root)).replace("\\", "/")
                if rel_path in contents:
                    continue
                if entry.suffix.lower() not in extensions:
                    continue
                is_test = _looks_like_test(rel_path)
                # Always load test files so graph-distance BFS has test nodes even
                # under tight max_files caps; they do not count toward the cap.
                if not is_test and len(contents) - reserved >= remaining_cap:
                    break
                try:
                    contents[rel_path] = entry.read_text(errors="replace")
                except Exception:
                    continue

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
