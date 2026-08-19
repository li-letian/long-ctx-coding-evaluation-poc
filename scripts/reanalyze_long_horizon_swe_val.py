"""Re-analyze long-horizon-swe-val instances with the latest dependency analyzer.

This is a thin wrapper around reanalyze_ahlhbench.py that targets only the
ahlhbench_long_horizon_swe_val directory. Run it after process_long_horizon_swe_val.py
finishes so C/C++/Rust/Ruby/PHP/Java improvements are applied to those instances.
"""

from __future__ import annotations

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
TARGET_DIR = DATA_DIR / "ahlhbench_long_horizon_swe_val"


def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def _patch_stats_per_file(patch: str) -> dict[str, dict[str, int]]:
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
    test_files = files_from_patch(test_patch)
    contents: dict[str, str] = {}
    if not test_files:
        return contents
    for filename in test_files:
        text = _git_show(repo_dir, base_commit, filename)
        if text is not None:
            contents[filename] = text
            continue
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
    repo = inst.repo
    if "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    for cand in (
        CLONES_DIR / f"{owner}__{name}",
        CLONES_DIR / f"{owner}__{name.replace('.', '_')}",
    ):
        if cand.exists():
            return cand
    return None


def main() -> None:
    if not TARGET_DIR.is_dir():
        print(f"Target directory not found: {TARGET_DIR}", flush=True)
        sys.exit(1)

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()
    graph_cache: dict[Path, Any] = {}

    instance_paths = sorted(TARGET_DIR.glob("*.json"))
    updated = 0
    skipped = 0
    failures = 0

    for idx, path in enumerate(instance_paths, 1):
        if path.name == "summary.json":
            continue
        try:
            inst = LongContextInstance.model_validate_json(path.read_text())
        except Exception as e:
            print(f"  [{idx}] {path.name}: load error {e}", flush=True)
            failures += 1
            continue

        repo_dir = _repo_dir_from_instance(inst)
        if repo_dir is None or not repo_dir.exists():
            print(f"  [{idx}] {path.name}: skip (no local clone)", flush=True)
            skipped += 1
            continue

        base_commit = inst.base_commit
        patch = inst.patch
        test_patch = inst.test_patch or ""

        patch_files = files_from_patch(patch) or inst.files_involved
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
            print(f"  Building repo graph for {inst.repo}...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=50_000, include_files=include_files
            )
            graph_cache[repo_dir] = dep_graph
            print(f"    -> {len(dep_graph.edges)} edges, {dep_graph.num_modules} modules", flush=True)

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
        inst_dict["task_type"] = inst.task_type.value
        if inst.language:
            inst_dict["language"] = inst.language.lower()
            inst_dict["languages"] = [l.lower() for l in inst.languages]

        verified_inst = LongContextInstance.model_validate(inst_dict)
        path.write_text(verified_inst.model_dump_json(indent=2) + "\n")
        updated += 1

    print(f"Updated {updated}, skipped {skipped}, failures {failures}", flush=True)


if __name__ == "__main__":
    main()
