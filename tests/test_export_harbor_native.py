"""Tests for the native Harbor exporter (scripts/export_harbor_native.py)."""

import json
import tomllib

import pytest

from scripts.export_harbor_native import (
    ahlhbench_metadata_block,
    as_list,
    difficulty_tier,
    export_task,
    render_test_sh,
    sanitize,
    short_description,
    split_gold_patch,
)


class TestHelpers:
    def test_as_list_from_list(self):
        assert as_list(["a", "b"]) == ["a", "b"]

    def test_as_list_from_json_string(self):
        assert as_list('["a", "b"]') == ["a", "b"]

    def test_as_list_from_plain_string(self):
        assert as_list("tests/test_x.py::test_y") == ["tests/test_x.py::test_y"]

    def test_as_list_empty(self):
        assert as_list("") == []
        assert as_list(None) == []
        assert as_list("[]") == []

    def test_sanitize(self):
        assert sanitize("pallets__flask-5818") == "pallets__flask-5818"
        assert sanitize("weird name/with:chars") == "weird_name_with_chars"
        assert len(sanitize("x" * 500)) == 120

    def test_short_description(self):
        assert short_description("Fix the bug. Details follow.") == "Fix the bug."
        assert short_description("") == ""
        assert len(short_description("word " * 200)) == 200

    def test_difficulty_tier(self):
        assert difficulty_tier(13) == "very_hard"
        assert difficulty_tier(8) == "hard"
        assert difficulty_tier(4) == "medium"
        assert difficulty_tier("") == "unknown"


class TestSplitGoldPatch:
    MIXED = (
        "diff --git a/src/chunk.py b/src/chunk.py\n"
        "--- a/src/chunk.py\n+++ b/src/chunk.py\n@@ -1 +1 @@\n-old\n+new\n"
        "diff --git a/test/test_chunk.py b/test/test_chunk.py\n"
        "--- /dev/null\n+++ b/test/test_chunk.py\n@@ -0,0 +1 @@\n+def test_chunk(): ...\n"
    )

    def test_splits_test_files_by_path(self):
        test_patch, gold = split_gold_patch(self.MIXED, ["test/test_chunk.py::test_chunk"])
        assert "test/test_chunk.py" in test_patch
        assert "src/chunk.py" not in test_patch
        assert "src/chunk.py" in gold
        assert "test/test_chunk.py" not in gold

    def test_splits_files_referenced_by_f2p(self):
        # file not under test/ but named in FAIL_TO_PASS
        patch = self.MIXED.replace("test/test_chunk.py", "checks/check_chunk.py")
        test_patch, gold = split_gold_patch(patch, ["checks/check_chunk.py::test_chunk"])
        assert "checks/check_chunk.py" in test_patch
        assert "src/chunk.py" in gold

    def test_no_diff_git_headers_returns_untouched(self):
        test_patch, gold = split_gold_patch("--- a/x.py\n+++ b/x.py\n", ["a"])
        assert test_patch == ""
        assert gold.startswith("---")

    def test_no_test_files_returns_untouched(self):
        patch = "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n"
        test_patch, gold = split_gold_patch(patch, ["test/test_a.py::test_x"])
        assert test_patch == ""
        assert gold == patch


class TestRenderTestSh:
    def _inst(self, lang):
        return {"instance_id": "o__r-1", "language": lang}

    def test_python_targeted_f2p(self):
        sh = render_test_sh(self._inst("python"), ["tests/test_a.py::test_x"], has_patch=True)
        assert "git apply /tests/test_patch.patch" in sh
        assert 'python -m pytest "${F2P[@]}"' in sh
        assert sh.startswith("#!/bin/bash")

    def test_python_full_suite_without_f2p(self):
        sh = render_test_sh(self._inst("python"), [], has_patch=False)
        assert "python -m pytest\n" in sh

    def test_other_languages_have_commands(self):
        assert "go test" in render_test_sh(self._inst("go"), [], False)
        assert "cargo test" in render_test_sh(self._inst("rust"), [], False)
        assert "dotnet test" in render_test_sh(self._inst("c#"), [], False)
        assert "phpunit" in render_test_sh(self._inst("php"), [], False)


def _swebench_instance(**overrides) -> dict:
    inst = {
        "instance_id": "octo__hello-1",
        "repo": "octo/hello",
        "base_commit": "0" * 40,
        "problem_statement": "Add chunk serializer & tests",
        "patch": "",
        "test_patch": "",
        "FAIL_TO_PASS": "[]",
        "language": "python",
        "task_type": "feature_integration",
        "source": "fea_bench",
        "created_at": "2026-01-01T00:00:00Z",
        "context_bracket": "64K",
        "difficulty": {
            "composite_score": 9, "graph_distance": 3,
            "afferent_coupling": 2, "efferent_coupling": 5,
            "change_entropy": 1.2, "probe_hard": True,
        },
    }
    inst.update(overrides)
    return inst


class TestExportTask:
    def test_swebench_style_roundtrip(self, tmp_path):
        inst = _swebench_instance(
            test_patch="diff --git a/test/test_a.py b/test/test_a.py\n--- /dev/null\n+++ b/test/test_a.py\n",
            FAIL_TO_PASS='["test/test_a.py::test_x"]',
            patch="diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n",
        )
        mode = export_task(inst, tmp_path, tmp_path / "no-sources-here")
        assert mode == "swebench:test_patch"

        task = tmp_path / "octo__hello-1"
        meta = tomllib.loads((task / "task.toml").read_text())
        assert meta["task"]["name"] == "octo__hello-1"
        assert meta["metadata"]["language"] == "python"
        assert meta["metadata"]["probe_hard"] == "True"
        assert meta["verifier"]["timeout_sec"] > 0

        assert (task / "instruction.md").read_text().startswith("Add chunk serializer")
        assert (task / "environment" / "Dockerfile").read_text().startswith(
            f"# AHLHBench task environment: octo__hello-1"
        )
        assert "test/test_a.py" in (task / "tests" / "test_patch.patch").read_text()
        assert (task / "tests" / "fail_to_pass.txt").read_text().strip() == "test/test_a.py::test_x"
        assert (task / "tests" / "test.sh").stat().st_mode & 0o111  # executable
        assert "src/a.py" in (task / "solution" / "gold.patch").read_text()

    def test_feature_task_tests_derived_from_gold_patch(self, tmp_path):
        """FEA-Bench style: no test_patch field; tests live inside the gold patch."""
        gold = (
            "diff --git a/src/chunk.py b/src/chunk.py\n--- a/src/chunk.py\n+++ b/src/chunk.py\n"
            "@@ -1 +1 @@\n-old\n+new\n"
            "diff --git a/test/test_chunk.py b/test/test_chunk.py\n--- /dev/null\n+++ b/test/test_chunk.py\n"
            "@@ -0,0 +1 @@\n+def test_chunk(): ...\n"
        )
        inst = _swebench_instance(
            patch=gold, FAIL_TO_PASS='["test/test_chunk.py::test_chunk"]',
        )
        mode = export_task(inst, tmp_path, tmp_path / "no-sources-here")
        assert mode == "swebench:test_patch"

        task = tmp_path / "octo__hello-1"
        assert "test/test_chunk.py" in (task / "tests" / "test_patch.patch").read_text()
        gold_out = (task / "solution" / "gold.patch").read_text()
        assert "src/chunk.py" in gold_out
        assert "test/test_chunk.py" not in gold_out

    def test_task_without_solution(self, tmp_path):
        inst = _swebench_instance()
        export_task(inst, tmp_path, tmp_path / "no-sources-here")
        assert not (tmp_path / "octo__hello-1" / "solution").exists()

    def test_metadata_block_injected_into_native_toml(self, tmp_path):
        toml_file = tmp_path / "task.toml"
        toml_file.write_text('version = "1.0"\n\n[metadata]\n')
        from scripts.export_harbor_native import inject_metadata
        inject_metadata(toml_file, _swebench_instance())
        meta = tomllib.loads(toml_file.read_text())
        ah = meta["metadata"]["ahlhbench"]
        assert ah["instance_id"] == "octo__hello-1"
        assert ah["composite_score"] == 9.0
        assert ah["probe_hard"] is True
