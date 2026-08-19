"""Inspect ProgramBench metadata and document why it cannot be adapted to AHLHBench.

ProgramBench (https://github.com/facebookresearch/ProgramBench) evaluates agents on
reverse-engineering a compiled binary + documentation into a working codebase.  The
public GitHub repository only ships lightweight task metadata (`task.yaml` and
`tests.json`); the actual binaries, documentation, and test archives live in Docker
images and a HuggingFace dataset, and evaluation is performed by running containers.

This script loads the freely-available metadata, builds a per-task manifest, and
writes a blocker report instead of `LongContextInstance` records, because the
benchmark's "rebuild from scratch" task does not fit the issue→patch / repo-based
AHLHBench format and would require binary execution / Docker-based fuzzing to
validate.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = Path(
    os.environ.get(
        "PROGRAMBENCH_ROOT",
        str(
            PROJECT_ROOT
            / "scratch"
            / "bench_sources"
            / "programbench"
            / "src"
            / "programbench"
            / "data"
            / "tasks"
        ),
    )
)
OUTPUT_DIR = PROJECT_ROOT / "data" / "ahlhbench_program_bench"

GITHUB_REPO_URL = "https://github.com/facebookresearch/ProgramBench"
HF_DATASET_URL = "https://huggingface.co/datasets/programbench/ProgramBench-Tests"
WEBSITE_URL = "https://programbench.com"
ARXIV_URL = "https://arxiv.org/abs/2605.03546"
VALS_URL = "https://www.vals.ai/benchmarks/programbench"


def _image_name(instance_id: str) -> str:
    return f"programbench/{instance_id.replace('__', '_1776_')}"


def _load_one(task_dir: Path) -> dict[str, Any] | None:
    yaml_path = task_dir / "task.yaml"
    tests_path = task_dir / "tests.json"
    if not yaml_path.is_file() or not tests_path.is_file():
        return None

    config = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    tests_data = json.loads(tests_path.read_text(encoding="utf-8"))

    instance_id = task_dir.name
    repository = config.get("repository", "")
    commit = config.get("commit", "")
    language = config.get("language", "")
    difficulty = config.get("difficulty", "")
    eval_clean_hashes = config.get("eval_clean_hashes", []) or []

    branches = tests_data.get("branches", {})
    num_branches = len(branches)
    total_tests = 0
    active_tests = 0
    ignored_tests = 0
    ignored_branches = 0
    for branch, info in branches.items():
        tests = info.get("tests", []) or []
        total_tests += len(tests)
        if info.get("ignored", False):
            ignored_branches += 1
            continue
        branch_ignored_tests = info.get("ignored_tests", []) or []
        ignored_tests += len(branch_ignored_tests)
        active_tests += len(tests) - len(branch_ignored_tests)

    return {
        "instance_id": instance_id,
        "repository": repository,
        "commit": commit,
        "language": language,
        "difficulty": difficulty,
        "image_name": _image_name(instance_id),
        "num_branches": num_branches,
        "ignored_branches": ignored_branches,
        "total_tests": total_tests,
        "active_tests": active_tests,
        "ignored_tests": ignored_tests,
        "has_eval_clean_hashes": len(eval_clean_hashes) > 0,
    }


def main() -> int:
    if not SOURCE_ROOT.is_dir():
        print(f"ProgramBench source root not found: {SOURCE_ROOT}", file=sys.stderr)
        print("Clone it with:", file=sys.stderr)
        print(
            "  git clone --depth 1 https://github.com/facebookresearch/ProgramBench.git "
            f"{PROJECT_ROOT / 'scratch' / 'bench_sources' / 'programbench'}",
            file=sys.stderr,
        )
        return 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    entries: list[dict[str, Any]] = []
    skipped: list[str] = []
    for task_dir in sorted(SOURCE_ROOT.iterdir()):
        if not task_dir.is_dir():
            continue
        try:
            entry = _load_one(task_dir)
        except Exception as e:
            skipped.append(f"{task_dir.name}: {e}")
            continue
        if entry is None:
            continue
        entries.append(entry)

    if not entries:
        print("No ProgramBench task metadata found.", file=sys.stderr)
        return 1

    manifest_path = OUTPUT_DIR / "manifest.jsonl"
    with manifest_path.open("w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, sort_keys=True) + "\n")

    by_language = Counter(e["language"] for e in entries)
    by_difficulty = Counter(e["difficulty"] or "unspecified" for e in entries)
    total_active_tests = sum(e["active_tests"] for e in entries)
    total_ignored_tests = sum(e["ignored_tests"] for e in entries)
    missing_hashes = sum(1 for e in entries if not e["has_eval_clean_hashes"])
    missing_difficulty = sum(1 for e in entries if not e["difficulty"])

    blocker_report = {
        "dataset_name": "ahlhbench_program_bench",
        "processed": False,
        "reason": "ProgramBench is not compatible with the AHLHBench issue→patch pipeline.",
        "sources": {
            "github": GITHUB_REPO_URL,
            "huggingface": HF_DATASET_URL,
            "website": WEBSITE_URL,
            "arxiv": ARXIV_URL,
            "vals_leaderboard": VALS_URL,
        },
        "metadata_summary": {
            "total_tasks": len(entries),
            "by_language": dict(sorted(by_language.items(), key=lambda x: -x[1])),
            "by_difficulty": dict(sorted(by_difficulty.items(), key=lambda x: -x[1])),
            "total_branches": sum(e["num_branches"] for e in entries),
            "total_active_tests": total_active_tests,
            "total_ignored_tests": total_ignored_tests,
            "tasks_missing_difficulty": missing_difficulty,
            "tasks_missing_eval_clean_hashes": missing_hashes,
        },
        "blockers": [
            {
                "id": "no_issue_description",
                "severity": "blocking",
                "description": (
                    "Task metadata (task.yaml) only contains repository, commit, language, "
                    "and difficulty. There is no natural-language issue / task description "
                    "that can be used as LongContextInstance.problem_statement."
                ),
            },
            {
                "id": "binary_and_docs_not_in_metadata",
                "severity": "blocking",
                "description": (
                    "The compiled reference binary and its documentation are not included in "
                    "the GitHub repository or in the HuggingFace metadata. They live inside "
                    f"per-task Docker images (e.g., '{_image_name(entries[0]['instance_id'])}:task_cleanroom_v6') "
                    "hosted on DockerHub."
                ),
            },
            {
                "id": "evaluation_requires_binary_execution",
                "severity": "blocking",
                "description": (
                    "Scoring requires building the agent's submission and running ~248k "
                    "auto-generated behavioral tests inside Docker containers against the "
                    "rebuilt executable. This is binary-execution/fuzzing-based evaluation, "
                    "not a patch-applied-to-repo test suite."
                ),
            },
            {
                "id": "reference_is_full_codebase_not_patch",
                "severity": "blocking",
                "description": (
                    "The gold artifact is the entire original repository at a specific commit, "
                    "not a diff relative to a base commit. AHLHBench's LongContextInstance.patch "
                    "field expects a unified diff, and the standard harness applies it to "
                    "base_commit; neither concept maps to a from-scratch reconstruction task."
                ),
            },
            {
                "id": "no_static_complexity_signal",
                "severity": "blocking",
                "description": (
                    "AHLHBench filters by graph distance, coupling, change entropy, and files "
                    "touched in a patch. ProgramBench tasks start from an empty workspace, so "
                    "these static-complexity metrics are undefined."
                ),
            },
        ],
        "quality_long_tasks": 0,
        "emitted_instances": 0,
        "notes": [
            "A manifest of the freely-available metadata has been written to manifest.jsonl.",
            "To actually use ProgramBench, an agent must run the official harness with Docker "
            "and access to the per-task Docker images / HuggingFace test blobs.",
        ],
        "skipped_tasks": len(skipped),
        "skipped_details": skipped[:20],
    }

    (OUTPUT_DIR / "blocker_report.json").write_text(
        json.dumps(blocker_report, indent=2) + "\n", encoding="utf-8"
    )

    print(f"[programbench] Inspected {len(entries)} tasks from {SOURCE_ROOT}")
    print(f"[programbench] Languages: {dict(by_language)}")
    print(f"[programbench] Difficulty: {dict(by_difficulty)}")
    print(f"[programbench] Active tests: {total_active_tests:,}")
    print(f"[programbench] Emitted instances: 0")
    print(f"[programbench] Quality long tasks: 0")
    print(f"[programbench] Blocker report: {OUTPUT_DIR / 'blocker_report.json'}")
    print(f"[programbench] Metadata manifest: {manifest_path}")
    if skipped:
        print(f"[programbench] Skipped {len(skipped)} tasks")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
