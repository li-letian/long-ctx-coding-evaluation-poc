"""Process SWE-CI into AHLHBench instances.

SWE-CI (https://huggingface.co/datasets/skylenage-ai/SWE-CI) is a repository-level
benchmark built on the Continuous Integration loop. Each task provides a pair of
commits: a "current" (base) commit and a "target" (reference) commit. The agent
must evolve the codebase from the base to the target by closing the "test gap".

This adapter downloads the small metadata CSVs from HuggingFace, clones the
required public GitHub repositories, derives the gold diff between base and
target commits, builds dependency graphs, and emits LongContextInstance JSON
files. No Docker execution is performed.

Use --limit N to process only the first N instances for a quick test.
Use --split {default,default_v2,full,lite} to choose the SWE-CI split.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from huggingface_hub import hf_hub_download

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_swe_ci"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "swe_ci_raw"
SUPPORTED_EXTS = {"py", "js", "ts", "jsx", "tsx", "go", "rs", "java", "kt", "c", "cpp", "cc", "h", "hpp", "rb", "php"}


def is_test_file(path: str) -> bool:
    """Heuristic test-file detection."""
    path_lower = path.lower()
    parts = Path(path).parts
    name = parts[-1] if parts else path
    name_lower = name.lower()
    if any(p.lower() in {"tests", "test", "specs", "spec", "__tests__"} for p in parts):
        return True
    test_patterns = (
        "test_", "_test", "_tests", "tests_",
        ".test.", ".tests.", ".spec.", ".specs.",
        "_spec", "_specs", "_it", "_suite",
    )
    if any(name_lower.startswith(p) or name_lower.endswith(p) for p in test_patterns):
        return True
    if re.search(r"(^|[^a-zA-Z0-9])(Test[A-Z]|.*Test(s)?)\.[a-zA-Z0-9]+$", name):
        return True
    return False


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
        clone_url = f"https://github.com/{owner}/{name}.git"
        try:
            subprocess.run(
                ["git", "clone", "--quiet", "--filter=blob:none", clone_url, str(repo_dir)],
                check=True, timeout=300,
            )
        except Exception as e:
            print(f"[red]Error cloning {owner}/{name}: {e}")
            return None
    return repo_dir


def _git_diff(repo_dir: Path, base: str, target: str) -> str:
    try:
        result = subprocess.run(
            ["git", "diff", base, target],
            cwd=repo_dir, check=True, timeout=120,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        return result.stdout.decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  git diff failed: {e}")
        return ""


def _git_log_messages(repo_dir: Path, base: str, target: str) -> str:
    try:
        result = subprocess.run(
            ["git", "log", "--format=%h %s", f"{base}..{target}"],
            cwd=repo_dir, check=True, timeout=60,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        return result.stdout.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _split_diff_by_tests(diff: str) -> tuple[str, str]:
    """Split a unified diff into (code_patch, test_patch)."""
    code_hunks: list[str] = []
    test_hunks: list[str] = []
    current_hunk: list[str] = []
    current_is_test: bool | None = None

    def flush():
        nonlocal current_hunk, current_is_test
        if current_hunk and current_is_test is not None:
            if current_is_test:
                test_hunks.extend(current_hunk)
            else:
                code_hunks.extend(current_hunk)
        current_hunk = []

    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git a/"):
            flush()
            m = re.match(r"^diff --git a/(.*?) b/", line)
            filename = m.group(1) if m else ""
            current_is_test = is_test_file(filename)
            current_hunk.append(line)
        elif current_is_test is not None:
            current_hunk.append(line)
        else:
            # Leading garbage before first diff header
            pass
    flush()

    return "".join(code_hunks), "".join(test_hunks)


def _extract_tests_from_patch(test_patch: str) -> list[str]:
    """Best-effort extraction of Python test names from a test diff."""
    if not test_patch:
        return []
    matches = re.findall(
        r"^[ +]\s*(?:def|class)\s+(test_[a-zA-Z0-9_]+|Test[a-zA-Z0-9_]+)",
        test_patch, re.MULTILINE,
    )
    hunk_matches = re.findall(
        r"^@@.*@@\s*(?:def|class)\s+(test_[a-zA-Z0-9_]+|Test[a-zA-Z0-9_]+)",
        test_patch, re.MULTILINE,
    )
    return sorted(list(set(matches + hunk_matches)))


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


def _build_problem_statement(repo: str, current_sha: str, target_sha: str, log_messages: str, test_gap: int) -> str:
    parts = [
        f"# SWE-CI maintenance task: {repo}",
        f"",
        f"Evolve the repository from commit `{current_sha}` to `{target_sha}`.",
        f"The target commit is ahead of the current commit and introduces changes that close a test gap of {test_gap} test(s).",
        f"",
        f"## Commits in this evolution",
        f"",
    ]
    if log_messages.strip():
        parts.append(log_messages.strip())
    else:
        parts.append("(commit messages not available)")
    parts.append("")
    parts.append("Implement the necessary code changes so that the tests passing at the target commit also pass at the current commit.")
    return "\n".join(parts)


def _build_one(
    row: dict,
    repo_dir: Path,
    dep_graph,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    instance_id = row["task_id"]
    repo = row["repo"]
    current_sha = row["current_sha"]
    target_sha = row["target_sha"]
    test_gap = row.get("test_gap", 0)

    diff = _git_diff(repo_dir, current_sha, target_sha)
    if not diff:
        raise ValueError("empty diff between base and target commits")

    code_patch, test_patch = _split_diff_by_tests(diff)
    # Fallback: if code_patch is empty (e.g. only test additions), use full diff as patch
    patch = code_patch if code_patch else diff

    files = files_from_patch(diff)
    patch_stats = _patch_stats_per_file(diff)

    file_contents: dict[str, str] = {}
    for filename in files:
        text = _git_show(repo_dir, current_sha, filename)
        file_contents[filename] = text if text is not None else ""

    all_files = sorted(set(files))

    def _file_entry(filename: str) -> dict:
        s = patch_stats.get(filename, {"additions": 0, "deletions": 0, "changes": 0})
        return {"filename": filename, **s}

    log_messages = _git_log_messages(repo_dir, current_sha, target_sha)
    problem_statement = _build_problem_statement(repo, current_sha, target_sha, log_messages, test_gap)

    cand = PullRequestCandidate(
        repo=repo,
        pr_number=0,
        issue_number=None,
        title=instance_id,
        body=problem_statement,
        merged_at="",
        base_sha=current_sha,
        merge_sha=target_sha,
        changed_files=len(all_files),
        additions=sum(s["additions"] for s in patch_stats.values()),
        deletions=sum(s["deletions"] for s in patch_stats.values()),
        files=[_file_entry(f) for f in all_files],
        fail_to_pass=json.dumps(_extract_tests_from_patch(test_patch)),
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
    inst_dict["instance_id"] = instance_id
    inst_dict["repo"] = repo
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = json.dumps(_extract_tests_from_patch(test_patch))
    inst_dict["PASS_TO_PASS"] = "[]"
    inst_dict["version"] = ""
    inst_dict["environment_setup_commit"] = current_sha
    inst_dict["hints_text"] = ""
    inst_dict["language"] = "python"
    inst_dict["test_gap"] = test_gap
    inst_dict["target_sha"] = target_sha

    return LongContextInstance.model_validate(inst_dict)


def _download_metadata() -> dict[str, pd.DataFrame]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    metadata_dir = RAW_DIR / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    splits = {}
    for csv_name in ["default.csv", "default_v2.csv", "full.csv", "lite.csv"]:
        try:
            path = hf_hub_download(
                repo_id="skylenage-ai/SWE-CI",
                filename=f"metadata/{csv_name}",
                repo_type="dataset",
                local_dir=RAW_DIR,
                local_dir_use_symlinks=False,
            )
            splits[csv_name.replace(".csv", "")] = pd.read_csv(path)
        except Exception as e:
            print(f"Warning: could not download {csv_name}: {e}")
    return splits


def _load_metadata(split: str) -> pd.DataFrame:
    splits = _download_metadata()
    if split not in splits:
        raise ValueError(f"Unknown split '{split}'. Available: {list(splits.keys())}")

    df = splits[split].copy()

    # Splits without full metadata borrow repo_name/url/licence from default/lite
    if split in {"default_v2", "full"}:
        meta_sources = []
        for source_name in ["default", "lite"]:
            if source_name in splits:
                meta_sources.append(splits[source_name])
        if meta_sources:
            meta = pd.concat(meta_sources, ignore_index=True).drop_duplicates(subset=["task_id"])
            df = df.merge(meta[["task_id", "repo_name", "url", "licence"]], on="task_id", how="left")

    required = {"task_id", "current_sha", "target_sha"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Metadata missing required columns: {missing}")

    # Derive repo from task_id when repo_name is missing
    if "repo_name" not in df.columns or df["repo_name"].isna().all():
        df["repo_name"] = df["task_id"].apply(_repo_from_task_id)
    df["repo_name"] = df["repo_name"].fillna(df["task_id"].apply(_repo_from_task_id))
    df["repo"] = df["repo_name"]

    if "url" not in df.columns:
        df["url"] = df["repo"].apply(lambda r: f"https://github.com/{r}.git" if r else "")
    if "licence" not in df.columns:
        df["licence"] = ""
    if "test_gap" not in df.columns:
        df["test_gap"] = 0

    return df


def _repo_from_task_id(task_id: str) -> str:
    """Infer owner/repo from task_id like owner__repo__sha__sha."""
    parts = task_id.split("__")
    if len(parts) >= 2:
        return f"{parts[0]}/{parts[1]}"
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", type=str, default="default", choices=["default", "default_v2", "full", "lite"],
                        help="SWE-CI split to process")
    parser.add_argument("--limit", type=int, default=0, help="Max instances to process (0 = all)")
    parser.add_argument("--skip-existing", action="store_true", help="Skip tasks whose output JSON already exists")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    df = _load_metadata(args.split)
    print(f"Loaded SWE-CI split '{args.split}' with {len(df)} tasks", flush=True)

    rows = df.to_dict("records")
    if args.limit:
        rows = rows[:args.limit]

    by_repo: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        repo = row.get("repo") or _repo_from_task_id(row["task_id"])
        row["repo"] = repo
        by_repo[repo].append(row)

    analyzer = DependencyAnalyzer()
    analyzer._compute_max_depth = lambda edges: 0
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []

    def _output_exists(instance_id: str) -> bool:
        safe_name = instance_id.replace("/", "__").replace(".", "_")
        return (OUTPUT_DIR / f"{safe_name}.json").is_file()

    for repo, repo_rows in by_repo.items():
        print(f"\n→ Processing repo {repo} ({len(repo_rows)} tasks)", flush=True)
        if "/" not in repo:
            failures.extend(f"{r['task_id']}: bad repo format" for r in repo_rows)
            continue
        owner, name = repo.split("/", 1)

        if args.skip_existing:
            repo_rows = [r for r in repo_rows if not _output_exists(r["task_id"])]
            if not repo_rows:
                print(f"  ⏭ all outputs already exist; skipping", flush=True)
                continue

        repo_dir = clone_repo(owner, name)
        if repo_dir is None:
            failures.extend(f"{r['task_id']}: clone failed" for r in repo_rows)
            continue

        first_commit = repo_rows[0]["current_sha"]
        try:
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", first_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{r['task_id']}: checkout failed ({e})" for r in repo_rows)
            continue

        repo_files: set[str] = set()
        for r in repo_rows:
            diff = _git_diff(repo_dir, r["current_sha"], r["target_sha"])
            repo_files.update(files_from_patch(diff))

        try:
            print(f"  Building dependency graph for {repo}...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=1_000, include_files=repo_files
            )
        except Exception as e:
            failures.extend(f"{r['task_id']}: dependency analysis failed ({e})" for r in repo_rows)
            continue

        for row in repo_rows:
            instance_id = row["task_id"]
            current_sha = row["current_sha"]
            try:
                if current_sha != first_commit:
                    subprocess.run(
                        ["git", "checkout", "--quiet", "-f", current_sha],
                        cwd=repo_dir, check=True, timeout=60,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                inst = _build_one(row, repo_dir, dep_graph, certifier, builder)
                if inst is None:
                    failures.append(f"{instance_id}: build returned None")
                    continue
                instances.append(inst)
                safe_name = instance_id.replace("/", "__").replace(".", "_")
                inst_path = OUTPUT_DIR / f"{safe_name}.json"
                inst_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {instance_id} -> files={static.files_touched}, gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{instance_id}: {e}")

    print(f"\nProcessed {len(instances)} new instances; {len(failures)} failures", flush=True)
    if failures:
        print("Failures:", *failures[:20], sep="\n  ")

    # Aggregate over all existing output files so re-runs report the full split.
    all_instances: list[LongContextInstance] = []
    for p in OUTPUT_DIR.glob("*.json"):
        if p.name == "summary.json":
            continue
        try:
            all_instances.append(LongContextInstance.model_validate_json(p.read_text()))
        except Exception:
            pass

    quality = []
    for inst in all_instances:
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

    print(f"\nQuality long tasks (score >= 4): {len(quality)} / {len(all_instances)}", flush=True)

    summary = {
        "dataset_name": "ahlhbench_swe_ci",
        "split": args.split,
        "source": "https://huggingface.co/datasets/skylenage-ai/SWE-CI",
        "github": "https://github.com/SKYLENAGE-AI/SWE-CI",
        "total_instances": len(all_instances),
        "quality_long_tasks": len(quality),
        "docker_executed": False,
        "by_language": {},
    }
    by_lang: dict[str, int] = defaultdict(int)
    for inst in all_instances:
        by_lang[inst.language] += 1
    summary["by_language"] = dict(by_lang)
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
