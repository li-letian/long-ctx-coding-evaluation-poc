"""Process OmniCode into AHLHBench instances.

OmniCode (https://github.com/seal-research/OmniCode, HF dataset
seal-research/OmniCode) contains 494 base SWE-bench-like instances across
Python, Java, and C++ plus 415 style-fixing instances. This script downloads the
JSON dataset, clones the required repositories, builds dependency graphs and
difficulty certificates, and emits LongContextInstance JSON files.

The benchmark also defines synthetic Test-Generation and Review-Response tasks
derived from the base instances (via test_patch and bad_patches/reviews). Those
task types are not emitted as separate AHLHBench records because they reuse the
same base patches and do not fit the current TaskType enum without schema
extensions; their metadata is preserved in each emitted instance for downstream
use.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance, TaskType

DATA_DIR = Path("/tmp/omnicode-data")
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_omni_code"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"

SUPPORTED_EXTS = {"py", "js", "ts", "jsx", "tsx", "go", "rs", "java", "c", "cpp", "cc", "h", "hpp", "rb", "php"}

FILE_MAP = {
    "omnicode_instances_python.json": ("python", TaskType.BUG_FIX),
    "omnicode_instances_java.json": ("java", TaskType.BUG_FIX),
    "omnicode_instances_cpp.json": ("c++", TaskType.BUG_FIX),
    "omnicode_style_instances_python.json": ("python", TaskType.REFACTORING),
    "omnicode_style_instances_java.json": ("java", TaskType.REFACTORING),
    "omnicode_style_instances_cpp.json": ("c++", TaskType.REFACTORING),
}


def _is_nan(value: Any) -> bool:
    try:
        import math
        return isinstance(value, float) and math.isnan(value)
    except Exception:
        return False


def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def patch_file_extensions(patch: str) -> set[str]:
    files = files_from_patch(patch)
    return {f.split(".")[-1] for f in files if "." in f}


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


def _load_json_dataset(data_dir: Path) -> list[tuple[dict, str, TaskType]]:
    """Load all OmniCode JSON files and annotate rows with language/task_type."""
    rows: list[tuple[dict, str, TaskType]] = []
    for filename, (lang, task_type) in FILE_MAP.items():
        path = data_dir / filename
        if not path.is_file():
            print(f"Warning: {path} not found, skipping", flush=True)
            continue
        with open(path) as f:
            data = json.load(f)
        if not isinstance(data, list):
            print(f"Warning: {filename} did not contain a list", flush=True)
            continue
        kept = 0
        for row in data:
            exts = patch_file_extensions(row.get("patch", ""))
            if exts and not exts.intersection(SUPPORTED_EXTS):
                continue
            rows.append((row, lang, task_type))
            kept += 1
        print(f"Loaded {len(data)} rows from {filename} ({kept} kept)", flush=True)
    return rows


def _build_one(
    row: dict,
    lang: str,
    task_type: TaskType,
    repo_dir: Path,
    dep_graph,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    instance_id = row["instance_id"]
    repo = row["repo"]
    base_commit = row["base_commit"]
    patch = row.get("patch", "")
    test_patch = row.get("test_patch", "") or ""

    files = files_from_patch(patch)
    patch_stats = _patch_stats_per_file(patch)

    file_contents: dict[str, str] = {}
    for filename in files:
        text = _git_show(repo_dir, base_commit, filename)
        file_contents[filename] = text if text is not None else ""

    test_file_contents = _read_test_files(test_patch, repo_dir, base_commit)
    file_contents.update(test_file_contents)

    all_files = files + [f for f in test_file_contents if f not in files]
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
        repo=repo,
        pr_number=0,
        issue_number=None,
        title=instance_id,
        body=row.get("problem_statement", ""),
        merged_at=str(row.get("created_at", "") or ""),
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
        repo_root=None,  # Avoid slow working-tree walk; PASS_TO_PASS comes from dataset
    )

    inst_dict = instance.model_dump()
    inst_dict["instance_id"] = instance_id
    inst_dict["repo"] = repo
    inst_dict["language"] = lang
    inst_dict["languages"] = sorted({lang} | set(inst_dict.get("languages", [])))
    inst_dict["task_type"] = task_type.value
    inst_dict["test_patch"] = test_patch

    fail_to_pass = row.get("FAIL_TO_PASS", "[]") or "[]"
    pass_to_pass = row.get("PASS_TO_PASS", "[]") or "[]"
    if isinstance(fail_to_pass, str):
        try:
            fail_to_pass = json.loads(fail_to_pass)
        except Exception:
            import ast
            fail_to_pass = ast.literal_eval(fail_to_pass)
    if isinstance(pass_to_pass, str):
        try:
            pass_to_pass = json.loads(pass_to_pass)
        except Exception:
            import ast
            pass_to_pass = ast.literal_eval(pass_to_pass)
    inst_dict["FAIL_TO_PASS"] = json.dumps(list(fail_to_pass))
    inst_dict["PASS_TO_PASS"] = json.dumps(list(pass_to_pass))
    inst_dict["version"] = str(row.get("version", "") or "")
    inst_dict["environment_setup_commit"] = str(row.get("environment_setup_commit", "") or "")
    inst_dict["hints_text"] = str(row.get("hints_text", "") or "") if not _is_nan(row.get("hints_text", "")) else ""

    # Preserve OmniCode-specific augmentation metadata so downstream tools can
    # reconstruct Test-Generation / Review-Response tasks if desired.
    if "bad_patches" in row:
        inst_dict["omnicode_bad_patches"] = row["bad_patches"]
    if "style_review" in row:
        inst_dict["omnicode_style_review"] = row["style_review"]
    if "original_instance_id" in row:
        inst_dict["omnicode_original_instance_id"] = row["original_instance_id"]

    return LongContextInstance.model_validate(inst_dict)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data_dir", type=Path, default=DATA_DIR, help="Directory containing downloaded OmniCode JSON files")
    parser.add_argument("--limit", type=int, default=0, help="Max instances to process (0 = all)")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    if not args.data_dir.is_dir():
        print(f"OmniCode data directory not found: {args.data_dir}", flush=True)
        print("Download with: hf download seal-research/OmniCode --repo-type dataset --local-dir /tmp/omnicode-data", flush=True)
        return

    all_rows = _load_json_dataset(args.data_dir)
    if args.limit:
        all_rows = all_rows[:args.limit]
    print(f"Total OmniCode rows to process: {len(all_rows)}", flush=True)

    by_repo: dict[str, list[tuple[dict, str, TaskType]]] = defaultdict(list)
    for row, lang, task_type in all_rows:
        repo = row.get("repo", "")
        if "/" not in repo:
            # Fallback: infer from instance_id like org__repo-123
            m = re.match(r"^([^_]+)__([^-]+)-\d+", row.get("instance_id", ""))
            if m:
                repo = f"{m.group(1)}/{m.group(2)}"
            row["repo"] = repo
        by_repo[repo].append((row, lang, task_type))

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
        already_done = [r for r in repo_rows if _output_exists(r[0]["instance_id"])]
        if len(already_done) == len(repo_rows):
            print(f"  ⏭ all {len(repo_rows)} outputs already exist; skipping", flush=True)
            continue
        if "/" not in repo:
            failures.extend(f"{r[0]['instance_id']}: bad repo format" for r in repo_rows)
            continue
        owner, name = repo.split("/", 1)
        repo_dir = clone_repo(owner, name)
        if repo_dir is None:
            failures.extend(f"{r[0]['instance_id']}: clone failed" for r in repo_rows)
            continue

        first_commit = repo_rows[0][0]["base_commit"]
        try:
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", first_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{r[0]['instance_id']}: checkout failed ({e})" for r in repo_rows)
            continue

        repo_files: set[str] = set()
        for r, _, _ in repo_rows:
            repo_files.update(files_from_patch(r.get("patch", "")))
            repo_files.update(files_from_patch(r.get("test_patch", "") or ""))

        try:
            print(f"  Building dependency graph for {repo}...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=1_000, include_files=repo_files
            )
        except Exception as e:
            failures.extend(f"{r[0]['instance_id']}: dependency analysis failed ({e})" for r in repo_rows)
            continue

        for row, lang, task_type in repo_rows:
            instance_id = row["instance_id"]
            try:
                # File contents are read directly from the base_commit via git show,
                # so we do not need to checkout each commit.
                inst = _build_one(row, lang, task_type, repo_dir, dep_graph, certifier, builder)
                if inst is None:
                    failures.append(f"{instance_id}: build returned None")
                    continue
                instances.append(inst)
                safe_name = instance_id.replace("/", "__").replace(".", "_")
                inst_path = OUTPUT_DIR / f"{safe_name}.json"
                inst_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {instance_id} ({lang}) -> gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{instance_id}: {e}")

    print(f"\nProcessed {len(instances)} instances; {len(failures)} failures", flush=True)
    if failures:
        print("Failures:", *failures[:30], sep="\n  ")

    print(f"\nProcessed {len(instances)} instances in this run; {len(failures)} failures", flush=True)

    # Build cumulative summary from all emitted instance files so re-runs that
    # skip already-processed repos still report the full dataset metrics.
    all_instance_files = [
        f for f in OUTPUT_DIR.glob("*.json")
        if f.name not in ("summary.json", "quality_long_tasks.json")
    ]
    by_lang: dict[str, int] = defaultdict(int)
    by_type: dict[str, int] = defaultdict(int)
    by_repo: dict[str, int] = defaultdict(int)
    quality: list[dict] = []

    for f in all_instance_files:
        try:
            data = json.loads(f.read_text())
        except Exception:
            continue
        lang = data.get("language", "unknown")
        task_type = data.get("task_type", "unknown")
        repo = data.get("repo", "unknown")
        by_lang[lang] += 1
        by_type[task_type] += 1
        by_repo[repo] += 1

        cert = data.get("difficulty_certificate")
        if cert and cert.get("static_analysis"):
            static = cert["static_analysis"]
            score = composite_score({
                "graph_distance": static["graph_distance"],
                "change_entropy": static["change_entropy"],
                "afferent_coupling": static["afferent_coupling"],
                "efferent_coupling": static["efferent_coupling"],
                "files_touched": static["files_touched"],
                "num_context_tokens": data.get("num_context_tokens", 0),
            })
            if score >= 4:
                quality.append({
                    "instance_id": data["instance_id"],
                    "repo": repo,
                    "language": lang,
                    "task_type": task_type,
                    "composite_score": score,
                    "graph_distance": static["graph_distance"],
                    "change_entropy": static["change_entropy"],
                    "total_coupling": static["afferent_coupling"] + static["efferent_coupling"],
                })

    total_instances = len(all_instance_files)
    print(f"\nCumulative: {total_instances} instances emitted", flush=True)
    print(f"Quality long tasks (score >= 4): {len(quality)} / {total_instances}", flush=True)

    summary = {
        "dataset_name": "ahlhbench_omni_code",
        "total_instances": total_instances,
        "quality_long_tasks": len(quality),
        "by_language": dict(sorted(by_lang.items())),
        "by_task_type": dict(sorted(by_type.items())),
        "by_repo": dict(sorted(by_repo.items(), key=lambda x: -x[1])[:20]),
    }
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (OUTPUT_DIR / "quality_long_tasks.json").write_text(json.dumps(quality, indent=2) + "\n")


if __name__ == "__main__":
    main()
