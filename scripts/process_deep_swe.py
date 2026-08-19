"""Process DeepSWE benchmark tasks into AHLHBench instances.

DeepSWE (https://github.com/datacurve-ai/deep-swe) provides 113 long-horizon
software-engineering tasks in Harbor task format. Each task contains a
repository URL, base commit, instruction (problem statement), a reference
solution patch, and verifier tests. This script clones the repositories,
computes dependency graphs and difficulty certificates, and emits
LongContextInstance JSON files compatible with the AHLHBench schema.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_deep_swe"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"
DEEPSWE_TASKS_DIR = Path(__file__).resolve().parent.parent / "deep-swe" / "tasks"

SUPPORTED_EXTS = {"py", "js", "ts", "jsx", "tsx", "go", "rs"}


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


def parse_repo_url(url: str) -> tuple[str, str]:
    """Return (owner, name) from a GitHub URL."""
    parsed = urlparse(url)
    parts = parsed.path.strip("/").split("/")
    if len(parts) >= 2:
        return parts[0], parts[1]
    raise ValueError(f"Cannot parse repo URL: {url}")


def clone_repo(owner: str, name: str, repo_url: str) -> Path | None:
    repo_dir = CLONES_DIR / f"{owner}__{name}"
    if not repo_dir.exists():
        CLONES_DIR.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                ["git", "clone", "--quiet", "--filter=blob:none", repo_url, str(repo_dir)],
                check=True, timeout=300,
            )
        except Exception as e:
            print(f"[red]Error cloning {owner}/{name}: {e}")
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
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    task_toml = task_dir / "task.toml"
    instruction_md = task_dir / "instruction.md"
    solution_patch_path = task_dir / "solution" / "solution.patch"
    test_patch_path = task_dir / "tests" / "test.patch"

    try:
        with open(task_toml, "rb") as f:
            cfg = tomllib.load(f)
    except Exception as e:
        print(f"  Error parsing {task_toml.name}: {e}", flush=True)
        return None

    metadata = cfg.get("metadata", {})
    task_id = metadata.get("task_id") or task_dir.name
    language = metadata.get("language", "")
    repo_url = metadata.get("repository_url", "")
    base_commit = metadata.get("base_commit_hash", "")
    display_title = metadata.get("display_title", "") or metadata.get("original_title", "")

    if not repo_url or not base_commit:
        print(f"  {task_id}: missing repo_url or base_commit", flush=True)
        return None

    owner, name = parse_repo_url(repo_url)

    patch = solution_patch_path.read_text(errors="replace") if solution_patch_path.is_file() else ""
    test_patch = test_patch_path.read_text(errors="replace") if test_patch_path.is_file() else ""
    problem_statement = instruction_md.read_text(errors="replace") if instruction_md.is_file() else ""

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

    cand = PullRequestCandidate(
        repo=f"{owner}/{name}",
        pr_number=0,
        issue_number=None,
        title=display_title or task_id,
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
    inst_dict["instance_id"] = f"deep_swe__{task_id}"
    inst_dict["repo"] = f"{owner}/{name}"
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = "[]"
    inst_dict["PASS_TO_PASS"] = "[]"
    inst_dict["version"] = ""
    inst_dict["environment_setup_commit"] = ""
    inst_dict["hints_text"] = ""
    inst_dict["language"] = language

    return LongContextInstance.model_validate(inst_dict)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    if not DEEPSWE_TASKS_DIR.is_dir():
        print(f"DeepSWE tasks directory not found: {DEEPSWE_TASKS_DIR}", flush=True)
        print("Clone it with: git clone https://github.com/datacurve-ai/deep-swe deep-swe", flush=True)
        sys.exit(1)

    task_dirs = sorted(d for d in DEEPSWE_TASKS_DIR.iterdir() if d.is_dir())
    print(f"DeepSWE tasks found: {len(task_dirs)}", flush=True)

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []

    def _output_exists(task_id: str) -> bool:
        safe_name = task_id.replace("/", "__").replace(".", "_")
        return (OUTPUT_DIR / f"deep_swe__{safe_name}.json").is_file()

    # Group by repo to reuse dependency graphs
    by_repo: dict[str, list[Path]] = defaultdict(list)
    for task_dir in task_dirs:
        try:
            with open(task_dir / "task.toml", "rb") as f:
                cfg = tomllib.load(f)
            repo_url = cfg.get("metadata", {}).get("repository_url", "")
            if repo_url:
                by_repo[repo_url].append(task_dir)
        except Exception as e:
            failures.append(f"{task_dir.name}: config read failed ({e})")

    for repo_url, repo_task_dirs in by_repo.items():
        try:
            owner, name = parse_repo_url(repo_url)
        except Exception as e:
            failures.extend(f"{d.name}: bad repo URL ({e})" for d in repo_task_dirs)
            continue

        print(f"\n→ Repo {owner}/{name} ({len(repo_task_dirs)} tasks)", flush=True)
        already_done = [d for d in repo_task_dirs if _output_exists(d.name)]
        if len(already_done) == len(repo_task_dirs):
            print(f"  ⏭ all outputs already exist; skipping", flush=True)
            continue

        repo_dir = clone_repo(owner, name, repo_url)
        if repo_dir is None:
            failures.extend(f"{d.name}: clone failed" for d in repo_task_dirs)
            continue

        # Use the base commit of the first pending task for graph building;
        # tasks from the same repo in DeepSWE typically share similar commits.
        first_task = [d for d in repo_task_dirs if not _output_exists(d.name)][0]
        try:
            with open(first_task / "task.toml", "rb") as f:
                first_cfg = tomllib.load(f)
            first_commit = first_cfg["metadata"]["base_commit_hash"]
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", first_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{d.name}: checkout failed ({e})" for d in repo_task_dirs)
            continue

        # Collect all patch/test files for this repo to ensure graph contains relevant nodes
        include_files: set[str] = set()
        for d in repo_task_dirs:
            try:
                patch = (d / "solution" / "solution.patch").read_text(errors="replace")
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
            failures.extend(f"{d.name}: dependency analysis failed ({e})" for d in repo_task_dirs)
            continue

        for task_dir in repo_task_dirs:
            task_id = task_dir.name
            if _output_exists(task_id):
                continue
            try:
                with open(task_dir / "task.toml", "rb") as f:
                    cfg = tomllib.load(f)
                base_commit = cfg["metadata"]["base_commit_hash"]
                if base_commit != first_commit:
                    subprocess.run(
                        ["git", "checkout", "--quiet", "-f", base_commit],
                        cwd=repo_dir, check=True, timeout=60,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                inst = _build_one(task_dir, repo_dir, dep_graph, certifier, builder)
                if inst is None:
                    failures.append(f"{task_id}: build returned None")
                    continue
                instances.append(inst)
                safe_name = task_id.replace("/", "__").replace(".", "_")
                inst_path = OUTPUT_DIR / f"deep_swe__{safe_name}.json"
                inst_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {task_id} ({inst.language}) -> gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{task_id}: {e}")

    print(f"\nProcessed {len(instances)} instances; {len(failures)} failures", flush=True)
    if failures:
        print("Failures:", *failures[:20], sep="\n  ")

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
        "dataset_name": "ahlhbench_deep_swe",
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
