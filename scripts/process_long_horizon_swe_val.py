"""Process the long-horizon-swe-val benchmark into AHLHBench instances.

Each task directory is named like:
    {owner_escaped}_{repo_escaped}_{pr1}_{pr2}_..._{prN}
where hyphens in owner/repo are replaced by underscores.

The directory contains:
- instruction.md  (problem statement)
- pr/pr.patch     (the main PR diff, git format)
- solution/golden.patch (reference solution, diff -ruN format)
- solution/pre_patch/*.patch (pre-requisite patches)
- tests/          (verifier tests)

We use the GitHub API to map PR numbers to base commits, clone the repo,
check out the base commit, build dependency graphs, and emit
LongContextInstance JSON files.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_long_horizon_swe_val"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"
TASKS_DIR = Path(os.environ.get(
    "LHSV_ROOT",
    Path(__file__).resolve().parents[1] / "data" / "sources" / "long-horizon-swe-val",
))

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
SUPPORTED_EXTS = {"py", "js", "ts", "jsx", "tsx", "go", "rs", "java", "c", "cpp", "cc", "h", "hpp"}


def _github_api(path: str) -> dict[str, Any] | None:
    """Call GitHub REST API (path like /repos/owner/repo/pulls/123)."""
    url = f"https://api.github.com{path}"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if GITHUB_TOKEN:
        req.add_header("Authorization", f"Bearer {GITHUB_TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"    GitHub API failed for {path}: {e}", flush=True)
        return None


def _candidate_splits(parts: list[str], first_num_idx: int) -> list[tuple[str, str]]:
    """Generate plausible owner/repo splits for a directory-name prefix."""
    candidates = []
    for i in range(1, first_num_idx):
        owner = "-".join(parts[:i])
        repo = "-".join(parts[i:first_num_idx])
        candidates.append((owner, repo))
    return candidates


def parse_dirname(dirname: str) -> tuple[str, str, list[int]] | None:
    """Parse 'owner_escaped_repo_escaped_pr1_pr2_...' into (owner, repo, pr_numbers).

    Because both owner and repo can contain hyphens (which are replaced by
    underscores in the directory name), we try every possible split and validate
    it against the GitHub API using the first PR number.
    """
    parts = dirname.split("_")
    first_num_idx = None
    for i, p in enumerate(parts):
        if p.isdigit():
            first_num_idx = i
            break
    if first_num_idx is None or first_num_idx < 2:
        return None
    prs = [int(p) for p in parts[first_num_idx:]]
    main_pr = prs[-1] if prs else 0

    for owner, repo in _candidate_splits(parts, first_num_idx):
        info = _github_api(f"/repos/{owner}/{repo}/pulls/{main_pr}")
        if info is not None and info.get("number") == main_pr:
            return owner, repo, prs
    return None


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


def clone_repo(owner: str, name: str) -> Path | None:
    repo_dir = CLONES_DIR / f"{owner}__{name}"
    if not repo_dir.exists():
        CLONES_DIR.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_ASKPASS"] = "false"
        env["SSH_ASKPASS"] = "false"
        try:
            subprocess.run(
                ["git", "clone", "--quiet", "--filter=blob:none", f"https://github.com/{owner}/{name}.git", str(repo_dir)],
                check=True, timeout=300, env=env,
            )
        except Exception as e:
            print(f"    [red]Error cloning {owner}/{name}: {e}", flush=True)
            return None
    return repo_dir


def composite_score(static: dict) -> int:
    s = 0
    gd = static.get("graph_distance", -1)
    if gd >= 3:
        s += 3
    elif gd >= 2:
        s += 2
    entropy = static.get("change_entropy", 0.0)
    if entropy > 1.0:
        s += 2
    elif entropy > 0.5:
        s += 1
    c = static.get("afferent_coupling", 0) + static.get("efferent_coupling", 0)
    if c >= 10:
        s += 3
    elif c >= 3:
        s += 2
    if static.get("files_touched", 0) >= 5:
        s += 1
    tokens = static.get("num_context_tokens", 0)
    if tokens > 128_000:
        s += 3
    elif tokens > 64_000:
        s += 2
    elif tokens > 32_000:
        s += 1
    return s


def _build_one(
    task_dir: Path,
    repo_dir: Path,
    dep_graph,
    base_commit: str,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    instruction_md = task_dir / "instruction.md"
    pr_patch_path = task_dir / "pr" / "pr.patch"
    test_patch_path = task_dir / "tests" / "test.patch"

    problem_statement = instruction_md.read_text(errors="replace") if instruction_md.is_file() else ""
    patch = pr_patch_path.read_text(errors="replace") if pr_patch_path.is_file() else ""
    test_patch = test_patch_path.read_text(errors="replace") if test_patch_path.is_file() else ""

    if not patch:
        print(f"  {task_dir.name}: no pr.patch found", flush=True)
        return None

    patch_files = files_from_patch(patch)
    patch_stats = _patch_stats_per_file(patch)

    file_contents: dict[str, str] = {}
    for filename in patch_files:
        text = _git_show(repo_dir, base_commit, filename)
        file_contents[filename] = text if text is not None else ""

    test_file_contents = _read_test_files(test_patch, repo_dir, base_commit)
    file_contents.update(test_file_contents)

    all_files = patch_files + [f for f in test_file_contents if f not in patch_files]
    seen: set[str] = set()
    unique_files: list[str] = []
    for f in all_files:
        if f not in seen:
            seen.add(f)
            unique_files.append(f)

    def _file_entry(filename: str) -> dict:
        s = patch_stats.get(filename, {"additions": 0, "deletions": 0, "changes": 0})
        return {"filename": filename, **s}

    parsed = parse_dirname(task_dir.name)
    if parsed is None:
        return None
    owner, name, prs = parsed

    cand = PullRequestCandidate(
        repo=f"{owner}/{name}",
        pr_number=prs[-1] if prs else 0,
        issue_number=None,
        title=task_dir.name,
        body=problem_statement,
        merged_at="",
        base_sha=base_commit,
        merge_sha="",
        changed_files=len(unique_files),
        additions=sum(s["additions"] for s in patch_stats.values()),
        deletions=sum(s["deletions"] for s in patch_stats.values()),
        files=[_file_entry(f) for f in unique_files],
    )

    certificate = certifier.certify(cand, dep_graph, file_contents)
    instance = builder.build(
        cand, dep_graph, certificate,
        file_contents=file_contents,
        gold_diff=patch,
        test_diff=test_patch,
        test_cmd="",
        repo_root=repo_dir,
    )

    inst_dict = instance.model_dump()
    inst_dict["instance_id"] = f"long_horizon_swe_val__{task_dir.name}"
    inst_dict["repo"] = f"{owner}/{name}"
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = "[]"
    inst_dict["PASS_TO_PASS"] = "[]"
    inst_dict["version"] = ""
    inst_dict["environment_setup_commit"] = ""
    inst_dict["hints_text"] = ""

    return LongContextInstance.model_validate(inst_dict)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    if not TASKS_DIR.is_dir():
        print(f"long-horizon-swe-val directory not found: {TASKS_DIR}", flush=True)
        sys.exit(1)

    task_dirs = sorted(d for d in TASKS_DIR.iterdir() if d.is_dir())
    print(f"long-horizon-swe-val tasks found: {len(task_dirs)}", flush=True)

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []

    def _output_exists(task_id: str) -> bool:
        safe_name = task_id.replace("/", "__").replace(".", "_")
        return (OUTPUT_DIR / f"long_horizon_swe_val__{safe_name}.json").is_file()

    # Group by repo to reuse dependency graphs and clones
    by_repo: dict[tuple[str, str], list[Path]] = defaultdict(list)
    for task_dir in task_dirs:
        parsed = parse_dirname(task_dir.name)
        if parsed is None:
            failures.append(f"{task_dir.name}: cannot parse directory name")
            continue
        owner, name, _ = parsed
        by_repo[(owner, name)].append(task_dir)

    for (owner, name), repo_task_dirs in by_repo.items():
        print(f"\n→ Repo {owner}/{name} ({len(repo_task_dirs)} tasks)", flush=True)

        repo_dir = clone_repo(owner, name)
        if repo_dir is None:
            failures.extend(f"{d.name}: clone failed" for d in repo_task_dirs)
            continue

        # Determine base commit for the first pending task in this repo
        first_task = None
        for d in repo_task_dirs:
            if not _output_exists(d.name):
                first_task = d
                break
        if first_task is None:
            print(f"  ⏭ all outputs already exist; skipping", flush=True)
            continue

        parsed = parse_dirname(first_task.name)
        assert parsed is not None
        _, _, prs = parsed
        main_pr = prs[-1] if prs else 0

        pr_info = _github_api(f"/repos/{owner}/{name}/pulls/{main_pr}")
        if pr_info is None:
            failures.extend(f"{d.name}: GitHub API failed for PR {main_pr}" for d in repo_task_dirs if not _output_exists(d.name))
            continue
        base_commit = pr_info.get("base", {}).get("sha", "")
        if not base_commit:
            failures.extend(f"{d.name}: no base commit from PR {main_pr}" for d in repo_task_dirs if not _output_exists(d.name))
            continue
        print(f"  base commit for PR #{main_pr}: {base_commit[:12]}", flush=True)

        try:
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", base_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{d.name}: checkout failed ({e})" for d in repo_task_dirs if not _output_exists(d.name))
            continue

        include_files: set[str] = set()
        for d in repo_task_dirs:
            try:
                patch = (d / "pr" / "pr.patch").read_text(errors="replace")
                test_patch = (d / "tests" / "test.patch").read_text(errors="replace")
                include_files.update(files_from_patch(patch))
                include_files.update(files_from_patch(test_patch))
            except Exception:
                pass

        try:
            print(f"  Building dependency graph...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=10_000, include_files=include_files
            )
            print(f"  -> {len(dep_graph.edges)} edges, {dep_graph.num_modules} modules", flush=True)
        except Exception as e:
            failures.extend(f"{d.name}: dependency analysis failed ({e})" for d in repo_task_dirs if not _output_exists(d.name))
            continue

        for task_dir in repo_task_dirs:
            task_id = task_dir.name
            if _output_exists(task_id):
                continue
            parsed = parse_dirname(task_id)
            if parsed is None:
                continue
            _, _, prs = parsed
            this_main_pr = prs[-1] if prs else 0

            # If different PR, fetch its base commit
            task_base_commit = base_commit
            if this_main_pr != main_pr:
                pr_info = _github_api(f"/repos/{owner}/{name}/pulls/{this_main_pr}")
                if pr_info:
                    task_base_commit = pr_info.get("base", {}).get("sha", base_commit)
                if task_base_commit != base_commit:
                    try:
                        subprocess.run(
                            ["git", "checkout", "--quiet", "-f", task_base_commit],
                            cwd=repo_dir, check=True, timeout=60,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                        # Rebuild graph for this commit if needed
                        dep_graph = analyzer.analyze_repo_directory(
                            repo_root=repo_dir, max_files=10_000, include_files=include_files
                        )
                    except Exception as e:
                        failures.append(f"{task_id}: checkout for PR {this_main_pr} failed ({e})")
                        continue

            try:
                inst = _build_one(task_dir, repo_dir, dep_graph, task_base_commit, certifier, builder)
                if inst is None:
                    failures.append(f"{task_id}: build returned None")
                    continue
                instances.append(inst)
                safe_name = task_id.replace("/", "__").replace(".", "_")
                inst_path = OUTPUT_DIR / f"long_horizon_swe_val__{safe_name}.json"
                inst_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {task_id} ({inst.language}) -> gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{task_id}: {e}")

        # Be nice to GitHub API rate limits
        time.sleep(1)

    print(f"\nProcessed {len(instances)} instances; {len(failures)} failures", flush=True)
    if failures:
        print("Failures:", *failures[:30], sep="\n  ")

    quality = []
    for inst in instances:
        static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
        if static is None:
            continue
        score = composite_score({
            "graph_distance": static.graph_distance,
            "change_entropy": static.change_entropy,
            "afferent_coupling": static.afferent_coupling,
            "efferent_coupling": static.efferent_coupling,
            "files_touched": static.files_touched,
            "num_context_tokens": inst.num_context_tokens,
        })
        if score >= 4:
            quality.append((inst.instance_id, inst.repo, inst.language, score, static.graph_distance, static.change_entropy, static.afferent_coupling + static.efferent_coupling))

    print(f"\nQuality long tasks (score >= 4): {len(quality)} / {len(instances)}", flush=True)
    for q in sorted(quality, key=lambda x: -x[3]):
        print(f"  {q[0]} ({q[1]}) score={q[3]} gd={q[4]} H={q[5]:.2f} C={q[6]}", flush=True)

    summary = {
        "dataset_name": "ahlhbench_long_horizon_swe_val",
        "total_instances": len(instances),
        "quality_long_tasks": len(quality),
        "by_language": {},
    }
    by_lang: dict[str, int] = defaultdict(int)
    for inst in instances:
        by_lang[inst.language] += 1
    summary["by_language"] = dict(by_lang)
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
