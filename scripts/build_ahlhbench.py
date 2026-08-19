"""Build the unified 'ahlhbench' dataset from mined PRs and SWE-bench Verified.

Merges:
1. Mined multi-language tasks (from data/extracted/)
2. Multi-file SWE-bench Verified Python tasks, enriched with AST dependency graphs
   and difficulty scores computed from local repository checkouts.

Outputs to data/ahlhbench/.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from rich.console import Console
from rich.progress import track

from datasets import load_dataset

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

console = Console()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
EXTRACTED_DIR = DATA_DIR / "extracted"
AHLHBENCH_DIR = DATA_DIR / "ahlhbench"
CLONES_DIR = Path(__file__).resolve().parent.parent / "scratch" / "clones"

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


def _read_test_files(test_patch: str, repo_dir: Path, base_commit: str) -> dict[str, str]:
    """Read test file contents from the repo at base_commit.

    For files that already exist at base_commit, read the committed version.
    For files added by the test_patch, reconstruct content from the diff's
    added lines so that import analysis still works.
    """
    test_files = files_from_patch(test_patch)
    contents: dict[str, str] = {}
    if not test_files:
        return contents

    for filename in test_files:
        filepath = repo_dir / filename
        try:
            # Make sure we are reading the base-commit version
            subprocess.run(
                ["git", "checkout", "--quiet", "-f", base_commit, "--", filename],
                cwd=repo_dir, check=True, timeout=30,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if filepath.is_file():
                contents[filename] = filepath.read_text(errors="replace")
                continue
        except Exception:
            pass

        # Fallback: reconstruct from test_patch diff for this file
        try:
            # Extract the hunk(s) for this file and keep added/context lines
            pattern = rf"^diff --git a/{re.escape(filename)} b/{re.escape(filename)}.*?^(?=diff --git a/|\Z)"
            match = re.search(pattern, test_patch, re.MULTILINE | re.DOTALL)
            if match:
                file_diff = match.group(0)
                # Keep lines that are added (+) or context ( ) in the new file.
                # Skip file metadata lines and "---"/"+++" headers.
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


def main() -> None:
    console.print("[bold green]Building ahlhbench Dataset[/bold green]\n")
    AHLHBENCH_DIR.mkdir(parents=True, exist_ok=True)
    CLONES_DIR.mkdir(parents=True, exist_ok=True)

    instances: list[LongContextInstance] = []

    # 1. Load custom mined tasks from data/extracted/
    console.print("[bold blue]1. Loading custom mined tasks...[/bold blue]")
    if EXTRACTED_DIR.exists():
        for path in EXTRACTED_DIR.glob("*.json"):
            if path.name.endswith("_summary.json"):
                continue
            try:
                inst = LongContextInstance.model_validate_json(path.read_text())
                instances.append(inst)
                # Save to ahlhbench
                (AHLHBENCH_DIR / path.name).write_text(inst.model_dump_json(indent=2) + "\n")
            except Exception as e:
                console.print(f"[red]Error loading {path.name}: {e}[/red]")
    
    console.print(f"Loaded {len(instances)} custom mined tasks.")

    # 2. Select and build SWE-bench Verified tasks
    console.print("\n[bold blue]2. Loading SWE-bench Verified from HuggingFace...[/bold blue]")
    ds = load_dataset("princeton-nlp/SWE-bench_Verified", split="test")
    
    # Filter multi-file tasks
    multi_file_rows = []
    for row in ds:
        files = files_from_patch(row.get("patch", ""))
        # Only take genuinely multi-file changes (>= 2 files involved)
        if len(files) >= 2:
            multi_file_rows.append(row)
            
    console.print(f"Found {len(multi_file_rows)} multi-file SWE-bench Verified tasks.")

    # Group by repo
    repo_buckets = defaultdict(list)
    for row in multi_file_rows:
        repo_buckets[row["repo"]].append(row)

    # We target around 100 total instances. Let's select up to 10 tasks per repo.
    selected_rows = []
    for repo in sorted(repo_buckets, key=lambda r: -len(repo_buckets[r])):
        bucket = repo_buckets[repo]
        # Sort by files involved (descending) to prefer harder tasks
        bucket.sort(key=lambda r: -len(files_from_patch(r["patch"])))
        take = min(12, len(bucket))
        selected_rows.extend(bucket[:take])
        if len(selected_rows) + len(instances) >= 110:
            break

    console.print(f"Selected {len(selected_rows)} SWE-bench Verified tasks to process.")

    # Setup tools for verification & schema building
    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    # Process each SWE-bench Verified task
    for row in track(selected_rows, description="Enriching SWE-bench tasks..."):
        repo = row["repo"]
        base_commit = row["base_commit"]
        patch = row["patch"]
        files = files_from_patch(patch)
        
        # Determine owner and name
        if "/" in repo:
            owner, name = repo.split("/")
        else:
            # Fallback mappings for common SWE-bench repos
            mapping = {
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
            }
            owner, name = mapping.get(repo.lower(), ("unknown", repo))

        repo_dir = CLONES_DIR / f"{owner}__{name}"

        # Local Git clone/fetch to checkout and inspect file contents
        if owner != "unknown":
            if not repo_dir.exists():
                clone_url = f"https://github.com/{owner}/{name}.git"
                try:
                    subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", clone_url, str(repo_dir)], check=True, timeout=240)
                except Exception as e:
                    console.print(f"[red]Error cloning {owner}/{name}: {e}[/red]")
                    continue
            try:
                # Checkout base commit
                subprocess.run(
                    ["git", "checkout", "--quiet", "-f", base_commit],
                    cwd=repo_dir, check=True, timeout=30,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            except Exception as e:
                console.print(f"[yellow]Skipping task: checkout failed for {repo} at {base_commit} ({e})[/yellow]")
                continue
        else:
            continue

        # Read actual file contents
        file_contents = {}
        for filename in files:
            filepath = repo_dir / filename
            if filepath.is_file():
                try:
                    file_contents[filename] = filepath.read_text(errors="replace")
                except Exception:
                    file_contents[filename] = ""
            else:
                file_contents[filename] = ""

        # Include test files in dependency analysis so graph_distance can be
        # computed from tests to patch files.
        test_patch = row.get("test_patch", "") or ""
        test_file_contents = _read_test_files(test_patch, repo_dir, base_commit)
        file_contents.update(test_file_contents)

        # Per-file patch statistics (needed for change entropy)
        patch_stats = _patch_stats_per_file(patch)

        # Build a repository-wide dependency graph for accurate distance/coupling
        dep_graph = analyzer.analyze_repo_directory(repo_root=repo_dir, max_files=50_000)

        # PR candidate mockup to run certifier
        from extractor.pr_miner import PullRequestCandidate
        all_files = files + [f for f in test_file_contents.keys() if f not in files]
        # Ensure unique ordering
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
            repo=f"{owner}/{name}",
            pr_number=0,
            issue_number=None,
            title=row.get("instance_id", "SWE-bench task"),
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

        # Build LongContextInstance Pydantic model
        instance = builder.build(
            cand, dep_graph, certificate,
            file_contents=file_contents,
            gold_diff=patch,
            test_diff=row.get("test_patch", ""),
            test_cmd="",
            repo_root=repo_dir
        )
        
        # Override specific SWE-bench compatibility fields
        inst_dict = instance.model_dump()
        inst_dict["instance_id"] = row["instance_id"]
        inst_dict["test_patch"] = row.get("test_patch", "")
        inst_dict["FAIL_TO_PASS"] = row.get("FAIL_TO_PASS", "[]")
        inst_dict["PASS_TO_PASS"] = row.get("PASS_TO_PASS", "[]")
        inst_dict["version"] = row.get("version", "")
        inst_dict["environment_setup_commit"] = row.get("environment_setup_commit", "")
        inst_dict["hints_text"] = row.get("hints_text", "")

        # Re-validate to ensure it remains a valid LongContextInstance
        verified_inst = LongContextInstance.model_validate(inst_dict)
        instances.append(verified_inst)

        safe_name = row["instance_id"].replace("/", "__").replace(".", "_")
        inst_path = AHLHBENCH_DIR / f"{safe_name}.json"
        inst_path.write_text(verified_inst.model_dump_json(indent=2) + "\n")

    # Generate unified summary report
    console.print(f"\n[bold green]ahlhbench dataset successfully built with {len(instances)} tasks![/bold green]")
    console.print(f"Saved all instances to: {AHLHBENCH_DIR}/")

    # Generate a summary JSON report
    summary = {
        "dataset_name": "ahlhbench",
        "total_instances": len(instances),
        "by_language": defaultdict(int),
        "by_difficulty": {"low": 0, "medium": 0, "high": 0},
        "by_task_type": defaultdict(int),
        "by_context_bracket": defaultdict(int),
    }

    for inst in instances:
        summary["by_language"][inst.language] += 1
        summary["by_task_type"][inst.task_type.value] += 1
        summary["by_context_bracket"][inst.context_bracket] += 1
        if inst.difficulty_score < 0.4:
            summary["by_difficulty"]["low"] += 1
        elif inst.difficulty_score < 0.7:
            summary["by_difficulty"]["medium"] += 1
        else:
            summary["by_difficulty"]["high"] += 1

    summary_path = DATA_DIR / "ahlhbench_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    console.print(f"Unified Summary report written to: {summary_path}")
    console.print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
