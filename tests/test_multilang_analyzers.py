"""Parser tests for Go / Rust / Java analyzers against known snippets."""

from extractor.dependency_analyzer import GoAnalyzer, JavaAnalyzer, RustAnalyzer


class TestGoAnalyzer:
    def setup_method(self):
        self.analyzer = GoAnalyzer()

    def test_single_import(self):
        src = 'package main\n\nimport "github.com/hashicorp/consul/api"\n'
        edges = self.analyzer.extract_edges("main.go", src)
        assert {e.target for e in edges} == {"github.com/hashicorp/consul/api"}

    def test_aliased_import(self):
        src = 'import api "github.com/hashicorp/consul/api"\n'
        assert {e.target for e in self.analyzer.extract_edges("main.go", src)} == {
            "github.com/hashicorp/consul/api"
        }

    def test_import_block(self):
        src = (
            "package main\n\nimport (\n"
            '\t"fmt"\n'
            '\t"github.com/minio/minio/cmd"\n'
            '\t"github.com/minio/minio/internal/config"\n'
            ")\n"
        )
        assert {e.target for e in self.analyzer.extract_edges("main.go", src)} == {
            "fmt", "github.com/minio/minio/cmd", "github.com/minio/minio/internal/config",
        }

    def test_dedupes(self):
        src = 'import "fmt"\n\nimport (\n\t"fmt"\n)\n'
        edges = self.analyzer.extract_edges("main.go", src)
        assert len(edges) == 1


class TestRustAnalyzer:
    def setup_method(self):
        self.analyzer = RustAnalyzer()

    def test_use_crate_path(self):
        src = "use crate::engine::Engine;\n"
        edges = self.analyzer.extract_edges("src/main.rs", src)
        # leading crate:: stripped; PascalCase item dropped -> module path
        assert {e.target for e in edges} == {"engine"}

    def test_use_keeps_lowercase_last_segment(self):
        src = "use crate::util::helpers;\n"
        assert {e.target for e in self.analyzer.extract_edges("src/main.rs", src)} == {"util/helpers"}

    def test_std_skipped(self):
        src = "use std::collections::HashMap;\nuse std::io;\n"
        assert self.analyzer.extract_edges("src/main.rs", src) == []

    def test_mod_declaration(self):
        # `mod parser;` is matched; `pub mod lexer` is not (coarse by design).
        src = "mod parser;\npub mod lexer {\n}\n"
        assert {e.target for e in self.analyzer.extract_edges("src/lib.rs", src)} == {"parser"}

    def test_super_and_self_segments_removed(self):
        src = "use super::super::config;\n"
        assert {e.target for e in self.analyzer.extract_edges("src/a/b.rs", src)} == {"config"}


class TestJavaAnalyzer:
    def setup_method(self):
        self.analyzer = JavaAnalyzer()

    def test_plain_import(self):
        src = "package org.example;\n\nimport org.mockito.Mockito;\nimport java.util.List;\n"
        assert {e.target for e in self.analyzer.extract_edges("src/Main.java", src)} == {
            "org/mockito/Mockito", "java/util/List",
        }

    def test_static_and_wildcard_imports_normalized(self):
        src = "import static org.junit.Assert.*;\nimport java.util.*;\n"
        assert {e.target for e in self.analyzer.extract_edges("src/Main.java", src)} == {
            "org/junit/Assert", "java/util",
        }

    def test_dedupes(self):
        src = "import java.util.List;\nimport java.util.List;\n"
        assert len(self.analyzer.extract_edges("src/Main.java", src)) == 1
