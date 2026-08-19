"""Process SWE-rebench V2 into AHLHBench instances.

SWE-rebench V2 (HF: nebius/SWE-rebench-V2) is a large-scale, decontaminated,
multilingual SWE-bench-style dataset (~32k tasks, 20 languages). Schema is
SWE-bench compatible:
  instance_id, repo, base_commit, problem_statement/pr_description, patch,
  test_patch, FAIL_TO_PASS, PASS_TO_PASS, created_at, image_name, language, etc.

Use --limit N to cap the number of tasks processed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from datasets import load_dataset

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_swe_rebench_v2"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"
SUPPORTED_EXTS = {
    "py", "js", "ts", "jsx", "tsx", "go", "rs", "java", "c", "cpp", "cc",
    "h", "hpp", "rb", "php", "kt", "cs", "scala", "swift", "m", "mm",
}
LANGUAGE_MAP = {
    "python": "python",
    "javascript": "javascript",
    "typescript": "typescript",
    "go": "go",
    "rust": "rust",
    "java": "java",
    "c": "c",
    "c++": "c++",
    "cpp": "c++",
    "ruby": "ruby",
    "php": "php",
    "kotlin": "kotlin",
    "csharp": "c#",
    "c#": "c#",
    "scala": "scala",
    "swift": "swift",
    "objective-c": "c",
}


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


def _build_one(
    row: dict,
    repo_dir: Path,
    dep_graph,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    instance_id = row["instance_id"]
    repo = row["repo"]
    base_commit = row["base_commit"]
    patch = row["patch"]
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
        repo_root=repo_dir,
    )

    inst_dict = instance.model_dump()
    inst_dict["instance_id"] = instance_id
    inst_dict["repo"] = repo
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = json.dumps(list(row.get("FAIL_TO_PASS", []) or []))
    inst_dict["PASS_TO_PASS"] = json.dumps(list(row.get("PASS_TO_PASS", []) or []))
    inst_dict["version"] = str(row.get("version", ""))
    inst_dict["environment_setup_commit"] = row.get("environment_setup_commit", "")
    inst_dict["hints_text"] = row.get("hints_text", "")
    lang = row.get("language", "")
    inst_dict["language"] = LANGUAGE_MAP.get(lang.lower(), lang.lower()) if lang else "python"

    return LongContextInstance.model_validate(inst_dict)


def _output_exists(instance_id: str) -> bool:
    safe_name = instance_id.replace("/", "__").replace(".", "_")
    return (OUTPUT_DIR / f"{safe_name}.json").is_file()


def main(split: str = "test", limit: int | None = None, offset: int = 0) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    ds = load_dataset("nebius/SWE-rebench-V2", split=split, streaming=True)
    rows = []
    for row in ds:
        if not row.get("instance_id"):
            continue
        exts = patch_file_extensions(row.get("patch", ""))
        if exts and exts.intersection(SUPPORTED_EXTS):
            rows.append(row)
        if limit is not None and len(rows) >= offset + limit:
            break

    if offset:
        rows = rows[offset:]

    print(f"SWE-rebench V2 ({split}): {len(rows)} supported tasks (offset={offset}, limit={limit})", flush=True)

    by_repo: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_repo[row["repo"]].append(row)

    analyzer = DependencyAnalyzer()
    analyzer._compute_max_depth = lambda edges: 0
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []

    for repo, repo_rows in by_repo.items():
        already_done = [r for r in repo_rows if _output_exists(r["instance_id"])]
        if len(already_done) == len(repo_rows):
            print(f"  ⏭ all {len(repo_rows)} outputs already exist; skipping", flush=True)
            continue
        print(f"\n→ Processing repo {repo} ({len(repo_rows)} tasks)", flush=True)
        if "/" not in repo:
            failures.extend(f"{r['instance_id']}: bad repo format" for r in repo_rows)
            continue
        owner, name = repo.split("/", 1)
        repo_dir = clone_repo(owner, name)
        if repo_dir is None:
            failures.extend(f"{r['instance_id']}: clone failed" for r in repo_rows)
            continue

        first_commit = repo_rows[0]["base_commit"]
        try:
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", first_commit],
                cwd=repo_dir, check=True, timeout=120,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            failures.extend(f"{r['instance_id']}: checkout failed ({e})" for r in repo_rows)
            continue

        repo_files: set[str] = set()
        for r in repo_rows:
            repo_files.update(files_from_patch(r.get("patch", "")))
            repo_files.update(files_from_patch(r.get("test_patch", "") or ""))

        try:
            print(f"  Building dependency graph for {repo}...", flush=True)
            dep_graph = analyzer.analyze_repo_directory(
                repo_root=repo_dir, max_files=1_000, include_files=repo_files
            )
        except Exception as e:
            failures.extend(f"{r['instance_id']}: dependency analysis failed ({e})" for r in repo_rows)
            continue

        for row in repo_rows:
            instance_id = row["instance_id"]
            base_commit = row["base_commit"]
            try:
                if base_commit != first_commit:
                    subprocess.run(
                        ["git", "checkout", "--quiet", "-f", base_commit],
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
                    print(f"  ✓ {instance_id} -> gd={static.graph_distance}, H={static.change_entropy:.2f}, Ca={static.afferent_coupling}, Ce={static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{instance_id}: {e}")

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

    summary = {
        "dataset_name": "ahlhbench_swe_rebench_v2",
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="train")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    main(split=args.split, limit=args.limit, offset=args.offset)
