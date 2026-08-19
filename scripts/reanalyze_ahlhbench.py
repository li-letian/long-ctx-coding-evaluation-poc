"""Re-analyze existing ahlhbench instances with improved dependency analysis.

Reads each data/ahlhbench_*/**.json file, re-builds the dependency graph using the
improved analyzer (Python relative imports, TS path aliases / monorepo mappings,
test-file priority), re-runs the difficulty certifier, and writes the updated
instance back.

This is faster than re-running the original processor scripts because it does not
re-fetch datasets or re-clone repositories.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"

# Legacy SWE-bench Verified repos use a bare repo name without owner.
OWNER_MAPPING = {
    "django": ("django", "django"),
    "sympy": ("sympy", "sympy"),
    "matplotlib": ("matplotlib", "matplotlib"),
    "sphinx": ("sphinx-doc", "sphinx"),
    "pytest": ("pytest-dev", "pytest"),
    "scikit-learn": ("scikit-learn", "scikit-learn"),
    "xarray": ("pydata", "xarray"),
    "pylint": ("pylint-dev", "pylint"),
    "astropy": ("astropy", "astropy"),
    "seaborn": ("mwaskom", "seaborn"),
    "flask": ("pallets", "flask"),
    "requests": ("psf", "requests"),
    "react": ("react", "react"),
    "express": ("expressjs", "express"),
}


def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def _patch_stats_per_file(patch: str) -> dict[str, dict[str, int]]:
    """Estimate additions/deletions/changes per file from a unified diff."""
    stats: dict[str, dict[str, int]] = {}
    current_file: str | None = None
    for line in patch.splitlines():
        m = re.match(r"^diff --git a/(.*?) b/\1", line)
        if m:
            current_file = m.group(1)
            stats.setdefault(current_file, {"additions": 0, "deletions": 0, "changes": 0})
            continue
        if current_file is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            stats[current_file]["additions"] += 1
            stats[current_file]["changes"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            stats[current_file]["deletions"] += 1
            stats[current_file]["changes"] += 1
    return stats


def _git_show(repo_dir: Path, commit: str, filename: str) -> str | None:
    """Read a file at a specific commit without touching the working tree."""
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:{filename}"],
            cwd=repo_dir, check=True, timeout=30,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        return result.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None


def _read_test_files(test_patch: str, repo_dir: Path, base_commit: str) -> dict[str, str]:
    """Read test file contents from the repo at base_commit."""
    test_files = files_from_patch(test_patch)
    contents: dict[str, str] = {}
    if not test_files:
        return contents

    for filename in test_files:
        text = _git_show(repo_dir, base_commit, filename)
        if text is not None:
            contents[filename] = text
            continue

        # Fallback: reconstruct from test_patch diff for newly added test files
        try:
            pattern = rf"^diff --git a/{re.escape(filename)} b/{re.escape(filename)}.*?^(?=diff --git a/|\Z)"
            match = re.search(pattern, test_patch, re.MULTILINE | re.DOTALL)
            if match:
                file_diff = match.group(0)
                lines = []
                for line in file_diff.splitlines():
                    if line.startswith("+") and not line.startswith("+++"):
                        lines.append(line[1:])
                    elif line.startswith(" "):
                        lines.append(line[1:])
                contents[filename] = "\n".join(lines)
        except Exception:
            pass

    return contents


def _repo_dir_from_instance(inst: LongContextInstance) -> Path | None:
    """Map repo name to local clone directory."""
    repo = inst.repo
    owner: str | None = None
    name: str | None = None

    if "/" in repo:
        owner, name = repo.split("/", 1)
    else:
        owner, name = OWNER_MAPPING.get(repo.lower(), (None, None))

    if owner is None:
        # Last resort: infer from instance_id like owner__repo-1234
        m = re.match(r"^([^_]+)__([^-]+)-", inst.instance_id)
        if m:
            owner, name = m.group(1), m.group(2)
        else:
            return None

    for cand in (
        CLONES_DIR / f"{owner}__{name}",
        CLONES_DIR / f"{owner}__{name.replace('.', '_')}",
    ):
        if cand.exists():
            return cand
    return None


def _process_instance(
    path: Path,
    analyzer: DependencyAnalyzer,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
    graph_cache: dict[Path, Any],
) -> tuple[bool, bool]:
    """Re-analyze a single instance file. Returns (updated, skipped)."""
    try:
        inst = LongContextInstance.model_validate_json(path.read_text())
    except Exception as e:
        print(f"  Error loading {path.name}: {e}", flush=True)
        return False, False

    repo_dir = _repo_dir_from_instance(inst)
    if repo_dir is None or not repo_dir.exists():
        return False, True

    base_commit = inst.base_commit
    patch = inst.patch
    test_patch = inst.test_patch or ""

    patch_files = files_from_patch(patch)
    if not patch_files:
        patch_files = inst.files_involved

    patch_stats = _patch_stats_per_file(patch)

    file_contents: dict[str, str] = {}
    for filename in patch_files:
        text = _git_show(repo_dir, base_commit, filename)
        file_contents[filename] = text if text is not None else ""

    test_file_contents = _read_test_files(test_patch, repo_dir, base_commit)
    file_contents.update(test_file_contents)

    include_files = set(patch_files) | set(test_file_contents.keys())

    if repo_dir in graph_cache:
        dep_graph = graph_cache[repo_dir]
    else:
        print(f"    Building repo graph for {inst.repo}...", flush=True)
        dep_graph = analyzer.analyze_repo_directory(
            repo_root=repo_dir, max_files=1_000, include_files=include_files
        )
        graph_cache[repo_dir] = dep_graph
        print(f"      -> {len(dep_graph.edges)} edges, {dep_graph.num_modules} modules", flush=True)

    all_files = patch_files + [f for f in test_file_contents.keys() if f not in patch_files]
    seen = set()
    unique_files = []
    for f in all_files:
        if f not in seen:
            seen.add(f)
            unique_files.append(f)

    def _file_entry(filename: str) -> dict:
        s = patch_stats.get(filename, {"additions": 0, "deletions": 0, "changes": 0})
        return {"filename": filename, **s}

    cand = PullRequestCandidate(
        repo=inst.repo,
        pr_number=0,
        issue_number=None,
        title=inst.instance_id,
        body=inst.problem_statement,
        merged_at=inst.created_at,
        base_sha=base_commit,
        merge_sha="",
        changed_files=len(unique_files),
        additions=sum(s["additions"] for s in patch_stats.values()),
        deletions=sum(s["deletions"] for s in patch_stats.values()),
        files=[_file_entry(f) for f in unique_files],
        fail_to_pass=inst.FAIL_TO_PASS or "[]",
    )

    certificate = certifier.certify(cand, dep_graph, file_contents)

    new_inst = builder.build(
        cand, dep_graph, certificate,
        file_contents=file_contents,
        gold_diff=patch,
        test_diff=test_patch,
        test_cmd=inst.test_cmd,
        repo_root=repo_dir,
    )

    inst_dict = new_inst.model_dump()
    inst_dict["instance_id"] = inst.instance_id
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = inst.FAIL_TO_PASS
    inst_dict["PASS_TO_PASS"] = inst.PASS_TO_PASS
    inst_dict["version"] = inst.version
    inst_dict["environment_setup_commit"] = inst.environment_setup_commit
    inst_dict["hints_text"] = inst.hints_text
    # Preserve original task type and language; reclassification from instance_id
    # is not meaningful and would distort reporting.
    inst_dict["task_type"] = inst.task_type.value
    if inst.language:
        inst_dict["language"] = inst.language.lower()
        inst_dict["languages"] = [l.lower() for l in inst.languages]

    verified_inst = LongContextInstance.model_validate(inst_dict)
    path.write_text(verified_inst.model_dump_json(indent=2) + "\n")
    return True, False


def main() -> None:
    print("Re-analyzing ahlhbench instances\n", flush=True)

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()
    graph_cache: dict[Path, Any] = {}

    dataset_dirs = sorted(d for d in DATA_DIR.glob("ahlhbench_*") if d.is_dir() and d.name != "ahlhbench_long_horizon_swe_val")
    if not dataset_dirs:
        dataset_dirs = [DATA_DIR / "ahlhbench"]

    total_updated = 0
    total_skipped = 0
    total_failures = 0

    for dataset_dir in dataset_dirs:
        print(f"Dataset: {dataset_dir.name}", flush=True)
        instance_paths = sorted(dataset_dir.rglob("*.json"))
        updated = 0
        skipped = 0
        failures = 0

        for idx, path in enumerate(instance_paths, 1):
            if path.name == "summary.json":
                continue
            try:
                did_update, did_skip = _process_instance(
                    path, analyzer, certifier, builder, graph_cache
                )
                if did_update:
                    updated += 1
                elif did_skip:
                    skipped += 1
                    print(f"  [{idx}] {path.stem}: skip (no local clone)", flush=True)
            except Exception as e:
                failures += 1
                print(f"  [{idx}] {path.stem}: failure {e}", flush=True)

        print(f"  Updated {updated}, skipped {skipped}, failures {failures}\n", flush=True)
        total_updated += updated
        total_skipped += skipped
        total_failures += failures

    print(f"Total: updated {total_updated}, skipped {total_skipped}, failures {total_failures}", flush=True)


if __name__ == "__main__":
    main()
