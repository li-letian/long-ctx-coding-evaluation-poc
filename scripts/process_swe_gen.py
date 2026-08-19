"""Process SWE-gen datasets (JS/Go/Cpp/Java/FN) into AHLHBench instances.

SWE-gen tasks are already in Harbor format:
    tasks/{owner}__{repo}-{pr_number}/
        instruction.md      problem statement
        task.toml           metadata
        environment/bug.patch   reverse patch from HEAD to buggy base
        solution/fix.patch      golden fix
        tests/              test files (repo-relative paths)

We use the GitHub API to map the PR number to a base commit, clone the repo,
check out the base commit, build dependency graphs, and emit LongContextInstance
JSON files.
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

# Map dataset names to their local clone paths and output source tags.
# Clone the SWE-gen datasets first, e.g.:
#   git clone --depth 1 https://github.com/abundant-ai/SWE-gen-JS data/sources/swe-gen-js
_SOURCES = Path(os.environ.get("SWE_GEN_ROOT", Path(__file__).resolve().parents[1] / "data" / "sources"))
DATASETS: dict[str, tuple[str, str]] = {
    "swe-gen-js": (str(_SOURCES / "swe-gen-js"), "swe_gen_js"),
    "swe-gen-go": (str(_SOURCES / "swe-gen-go"), "swe_gen_go"),
    "swe-gen-cpp": (str(_SOURCES / "swe-gen-cpp"), "swe_gen_cpp"),
    "swe-gen-java": (str(_SOURCES / "swe-gen-java"), "swe_gen_java"),
    "swe-gen-fn": (str(_SOURCES / "swe-gen-fn"), "swe_gen_fn"),
}

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_swe_gen"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
SUPPORTED_EXTS = {"py", "js", "ts", "jsx", "tsx", "go", "rs", "java", "c", "cpp", "cc", "h", "hpp", "rb", "php", "hs", "lhs", "purs", "ex", "exs", "ml", "mli", "re", "rei", "erl", "clj", "cljc", "dart", "swift"}


def _github_api(path: str) -> dict[str, Any] | None:
    url = f"https://api.github.com{path}"
    req = __import__("urllib.request").request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if GITHUB_TOKEN:
        req.add_header("Authorization", f"Bearer {GITHUB_TOKEN}")
    try:
        with __import__("urllib.request").request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"    GitHub API failed for {path}: {e}", flush=True)
        return None


def parse_dirname(dirname: str) -> tuple[str, str, int] | None:
    """Parse 'owner__repo-pr_number' into (owner, repo, pr_number)."""
    m = re.match(r"^([^_]+)__([^-]+)-(\d+)$", dirname)
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3))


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


def _collect_test_files(tests_dir: Path) -> list[str]:
    """Collect repo-relative test file paths from the task's tests/ tree.

    We assume the tests/ tree mirrors the repository layout, so the relative
    path inside tests/ is the repo-relative path.
    """
    files: list[str] = []
    if not tests_dir.is_dir():
        return files
    for f in tests_dir.rglob("*"):
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS:
            rel = f.relative_to(tests_dir).as_posix()
            files.append(rel)
    return files


def _build_one(
    task_dir: Path,
    repo_dir: Path,
    dep_graph,
    base_commit: str,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
    source_tag: str,
) -> LongContextInstance | None:
    instruction_md = task_dir / "instruction.md"
    fix_patch_path = task_dir / "solution" / "fix.patch"

    problem_statement = instruction_md.read_text(errors="replace") if instruction_md.is_file() else ""
    patch = fix_patch_path.read_text(errors="replace") if fix_patch_path.is_file() else ""

    if not patch:
        return None

    patch_files = files_from_patch(patch)
    patch_stats = _patch_stats_per_file(patch)

    file_contents: dict[str, str] = {}
    for filename in patch_files:
        text = _git_show(repo_dir, base_commit, filename)
        file_contents[filename] = text if text is not None else ""

    # Collect test files from tests/ directory and read their base-commit contents.
    tests_dir = task_dir / "tests"
    test_files = _collect_test_files(tests_dir)
    for filename in test_files:
        if filename not in file_contents:
            text = _git_show(repo_dir, base_commit, filename)
            if text is not None:
                file_contents[filename] = text

    all_files = patch_files + [f for f in test_files if f not in patch_files]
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
    owner, name, pr_number = parsed

    cand = PullRequestCandidate(
        repo=f"{owner}/{name}",
        pr_number=pr_number,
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
        test_diff="",
        test_cmd="",
        repo_root=repo_dir,
    )

    inst_dict = instance.model_dump()
    inst_dict["instance_id"] = f"{source_tag}__{task_dir.name}"
    inst_dict["repo"] = f"{owner}/{name}"
    inst_dict["source"] = source_tag
    inst_dict["test_patch"] = ""
    inst_dict["FAIL_TO_PASS"] = "[]"
    inst_dict["PASS_TO_PASS"] = "[]"

    return LongContextInstance.model_validate(inst_dict)


def process_dataset(dataset_name: str) -> None:
    tasks_path, source_tag = DATASETS[dataset_name]
    tasks_dir = Path(tasks_path) / "tasks"
    if not tasks_dir.is_dir():
        print(f"Dataset {dataset_name}: tasks dir not found at {tasks_dir}", flush=True)
        return

    output_subdir = OUTPUT_DIR / source_tag
    output_subdir.mkdir(parents=True, exist_ok=True)

    task_dirs = sorted(d for d in tasks_dir.iterdir() if d.is_dir())
    print(f"\nDataset {dataset_name}: {len(task_dirs)} task directories", flush=True)

    # Group by repo to reuse dependency graphs.
    by_repo: dict[tuple[str, str], list[Path]] = defaultdict(list)
    for td in task_dirs:
        parsed = parse_dirname(td.name)
        if parsed is None:
            continue
        owner, name, _ = parsed
        by_repo[(owner, name)].append(td)

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []

    for (owner, name), repo_tasks in by_repo.items():
        print(f"\n→ Repo {owner}/{name} ({len(repo_tasks)} tasks)", flush=True)
        repo_dir = clone_repo(owner, name)
        if repo_dir is None:
            failures.extend(f"{td.name}: clone failed" for td in repo_tasks)
            continue

        # Use the first task's PR to get a base commit. SWE-gen tasks for the
        # same repo may share a base commit; if not, we re-resolve per task.
        first_task = repo_tasks[0]
        _, _, first_pr = parse_dirname(first_task.name) or (None, None, 0)
        pr_info = _github_api(f"/repos/{owner}/{name}/pulls/{first_pr}") if first_pr else None
        if pr_info is None or not pr_info.get("base", {}).get("sha"):
            failures.extend(f"{td.name}: github api failed" for td in repo_tasks)
            continue
        first_commit = pr_info["base"]["sha"]

        try:
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", first_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{td.name}: checkout failed ({e})" for td in repo_tasks)
            continue

        repo_files: set[str] = set()
        for td in repo_tasks:
            patch_path = td / "patch.diff"
            test_patch_path = td / "test_patch.diff"
            if patch_path.exists():
                repo_files.update(files_from_patch(patch_path.read_text(errors="replace")))
            if test_patch_path.exists():
                repo_files.update(files_from_patch(test_patch_path.read_text(errors="replace")))

        try:
            print(f"  Building dependency graph for {owner}/{name}...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=1_000, include_files=repo_files
            )
        except Exception as e:
            failures.extend(f"{td.name}: dependency analysis failed ({e})" for td in repo_tasks)
            continue

        for td in repo_tasks:
            _, _, pr_number = parse_dirname(td.name) or (None, None, 0)
            base_commit = first_commit
            if pr_number != first_pr:
                pr_info2 = _github_api(f"/repos/{owner}/{name}/pulls/{pr_number}")
                if pr_info2 and pr_info2.get("base", {}).get("sha"):
                    base_commit = pr_info2["base"]["sha"]
                    try:
                        subprocess.run(
                            ["git", "checkout", "--quiet", "-f", base_commit],
                            cwd=repo_dir, check=True, timeout=60,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                    except Exception as e:
                        failures.append(f"{td.name}: checkout failed ({e})")
                        continue
            try:
                inst = _build_one(td, repo_dir, dep_graph, base_commit, certifier, builder, source_tag)
                if inst is None:
                    failures.append(f"{td.name}: build returned None")
                    continue
                instances.append(inst)
                out_path = output_subdir / f"{inst.instance_id.replace('/', '__').replace('.', '_')}.json"
                out_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {inst.instance_id} -> gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{td.name}: {e}")

    print(f"\n{dataset_name}: processed {len(instances)} instances; {len(failures)} failures", flush=True)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    # Process only datasets that are locally available.
    for dataset_name in DATASETS:
        tasks_path, _ = DATASETS[dataset_name]
        if not Path(tasks_path).is_dir():
            print(f"Skipping {dataset_name}: clone {tasks_path} first", flush=True)
            continue
        process_dataset(dataset_name)
        # Be gentle with GitHub API rate limits between repos.
        time.sleep(2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Allow processing a single dataset by name, e.g. scripts/process_swe_gen.py swe-gen-js
        ds_name = sys.argv[1]
        if ds_name in DATASETS:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            CLONES_DIR.mkdir(parents=True, exist_ok=True)
            process_dataset(ds_name)
        else:
            print(f"Unknown dataset {ds_name}. Available: {list(DATASETS.keys())}")
    else:
        main()
