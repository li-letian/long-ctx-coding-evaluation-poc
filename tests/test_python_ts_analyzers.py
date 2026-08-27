"""AST/import parser tests against known code snippets (extractor.dependency_analyzer)."""

from extractor.dependency_analyzer import PythonAnalyzer, TypeScriptAnalyzer


class TestPythonAnalyzer:
    def setup_method(self):
        self.analyzer = PythonAnalyzer()

    def targets(self, file_path: str, source: str) -> set[str]:
        return {e.target for e in self.analyzer.extract_edges(file_path, source)}

    def test_plain_import(self):
        edges = self.analyzer.extract_edges("app.py", "import os.path\nimport django.db\n")
        assert {e.target for e in edges} == {"os/path", "django/db"}
        assert all(e.relation == "import" for e in edges)

    def test_import_from_absolute(self):
        src = "from django.db import models\nfrom requests.sessions import Session\n"
        assert self.targets("app.py", src) == {"django/db", "requests/sessions"}
        symbols = {tuple(e.symbols) for e in self.analyzer.extract_edges("app.py", src)}
        assert ("models",) in symbols and ("Session",) in symbols

    def test_relative_import_same_package(self):
        # pkg/sub/mod.py: from .utils import helper
        assert self.targets("pkg/sub/mod.py", "from .utils import helper\n") == {"pkg/sub/utils"}

    def test_relative_import_parent_package(self):
        # pkg/sub/mod.py: from ..core import engine
        assert self.targets("pkg/sub/mod.py", "from ..core import engine\n") == {"pkg/core"}

    def test_relative_import_beyond_root_returns_nothing(self):
        assert self.targets("mod.py", "from ..x import y\n") == set()

    def test_syntax_error_yields_no_edges(self):
        assert self.analyzer.extract_edges("bad.py", "def broken(:\n") == []

    def test_empty_source(self):
        assert self.analyzer.extract_edges("empty.py", "") == []


class TestTypeScriptAnalyzer:
    def setup_method(self):
        self.analyzer = TypeScriptAnalyzer()

    def targets(self, file_path: str, source: str) -> set[str]:
        return {e.target for e in self.analyzer.extract_edges(file_path, source)}

    def test_es_import_forms(self):
        src = """
import { helper } from './utils/helper';
import DefaultExport from "../core/engine";
import * as ns from './ns';
export { thing } from './reexport';
"""
        assert self.targets("src/app.ts", src) == {
            "./utils/helper", "../core/engine", "./ns", "./reexport",
        }

    def test_require_and_dynamic_import(self):
        src = """
const a = require('./a');
const b = import('./b');
"""
        assert self.targets("src/app.js", src) == {"./a", "./b"}

    def test_ts_import_require(self):
        src = "import foo = require('./foo');\n"
        assert self.targets("src/app.ts", src) == {"./foo"}

    def test_dedupes_repeated_targets(self):
        src = "import { a } from './x';\nimport { b } from './x';\n"
        edges = self.analyzer.extract_edges("src/app.ts", src)
        assert len(edges) == 1

    def test_side_effect_import(self):
        assert self.targets("src/app.ts", "import './polyfill';\n") == {"./polyfill"}
