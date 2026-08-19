"""CLI: Extract complex multi-file tasks from selected repositories."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.progress import track

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from curator.github_client import GitHubClient
from extractor.pr_miner import PRMiner
from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier, get_llm_fn_from_env
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance


console = Console()


@click.command()
@click.argument("repo", type=str)
@click.option("--token", envvar="GITHUB_TOKEN", default="", help="GitHub API token")
@click.option("--min-files", default=3, help="Minimum changed files per PR")
@click.option("--max-prs", default=20, help="Maximum PRs to analyze")
@click.option("--output-dir", default="data/extracted", help="Output directory")
def main(repo: str, token: str, min_files: int, max_prs: int, output_dir: str) -> None:
    """Extract tasks from a GitHub repository.

    REPO should be in 'owner/name' format (e.g. 'pallets/flask').
    """
    console.print(f"[bold]Task Extraction: {repo}[/bold]\n")

    owner, name = repo.split("/")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with GitHubClient(token=token) as client:
        miner = PRMiner(client)
        analyzer = DependencyAnalyzer()
        certifier = DifficultyCertifier(llm_fn=get_llm_fn_from_env())
        builder = TaskBuilder()

        import subprocess

        # Setup local scratch directory for repo clone
        scratch_dir = Path("scratch/clones")
        scratch_dir.mkdir(parents=True, exist_ok=True)
        repo_dir = scratch_dir / f"{owner}__{name}"

        console.print(f"Mining PRs (min {min_files} changed files)...")
        candidates = miner.mine(owner, name, min_changed_files=min_files, max_pages=max(1, max_prs // 10))
        candidates = candidates[:max_prs]

        console.print(f"Found {len(candidates)} candidate PRs\n")

        if candidates:
            # Clone once
            if not repo_dir.exists():
                console.print(f"Cloning {repo} to {repo_dir}...")
                clone_url = f"https://github.com/{repo}.git"
                try:
                    subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", clone_url, str(repo_dir)], check=True, timeout=180)
                except Exception as e:
                    console.print(f"[red]Error cloning {repo}: {e}[/red]")
                    return
            else:
                console.print(f"Using existing clone at {repo_dir}")
                try:
                    subprocess.run(["git", "fetch", "--quiet", "origin"], cwd=repo_dir, check=True, timeout=60)
                except Exception as e:
                    console.print(f"[yellow]Warning: git fetch failed: {e}[/yellow]")

        instances: list[LongContextInstance] = []
        for cand in track(candidates, description="Analyzing candidates..."):
            # Checkout base commit
            try:
                subprocess.run(
                    ["git", "checkout", "--quiet", "-f", cand.base_sha],
                    cwd=repo_dir, check=True, timeout=30,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            except Exception as e:
                console.print(f"[yellow]Skipping candidate {cand.instance_id}: git checkout failed ({e})[/yellow]")
                continue

            # Split candidate files into implementation and test files
            impl_files = [f for f in cand.file_paths if not builder.is_test_file(f)]
            test_files = [f for f in cand.file_paths if builder.is_test_file(f)]
            if not impl_files:
                impl_files = cand.file_paths

            # Resolve package directories for all implementation files to build a complete local dependency graph
            pkg_dirs = set()
            for filename in impl_files:
                p = Path(filename)
                if len(p.parents) > 1:
                    pkg_dirs.add(p.parents[1])  # e.g. packages/react-devtools-facade/src/a.js -> packages/react-devtools-facade
                if len(p.parents) > 0:
                    pkg_dirs.add(p.parents[0])  # e.g. src/flask/app.py -> src/flask
            
            # Read files in package directories to build the complete graph (limit to 150 files total)
            local_files = set(impl_files + test_files)
            for pkg_dir in pkg_dirs:
                full_pkg_dir = repo_dir / pkg_dir
                if full_pkg_dir.exists():
                    file_count = 0
                    for entry in full_pkg_dir.rglob("*"):
                        if entry.is_file() and entry.suffix in (".py", ".js", ".ts", ".jsx", ".tsx"):
                            rel_path = str(entry.relative_to(repo_dir)).replace("\\", "/")
                            if "node_modules" in rel_path or "build" in rel_path or ".git" in rel_path:
                                continue
                            local_files.add(rel_path)
                            file_count += 1
                            if file_count > 150:
                                break

            # Read actual contents of all resolved local files
            file_contents = {}
            for filename in sorted(list(local_files)):
                filepath = repo_dir / filename
                if filepath.is_file():
                    try:
                        file_contents[filename] = filepath.read_text(errors="replace")
                    except Exception:
                        file_contents[filename] = ""

            # Extract imports dependencies to build accurate context
            dep_graph = analyzer.analyze_files(file_contents)
            
            # Find neighbors in dependency graph
            neighbors = set()
            for edge in dep_graph.edges:
                if edge.source in impl_files:
                    neighbors.add(edge.target)
                if edge.target in impl_files:
                    neighbors.add(edge.source)
            
            # Read first-degree neighbor file contents
            for filename in neighbors:
                if filename not in file_contents:
                    filepath = repo_dir / filename
                    if filepath.is_file():
                        try:
                            file_contents[filename] = filepath.read_text(errors="replace")
                        except Exception:
                            pass

            # Re-analyze with complete context file contents
            dep_graph = analyzer.analyze_files(file_contents)
            certificate = certifier.certify(cand, dep_graph, file_contents)

            if certificate.overall_score < 0.2:
                continue

            # Extract gold diff (patch) and test diff (test_patch) separately
            gold_diff = builder.get_gold_diff(repo_dir, cand.base_sha, cand.merge_sha, impl_files)
            test_diff = builder.get_gold_diff(repo_dir, cand.base_sha, cand.merge_sha, test_files)

            instance = builder.build(
                cand, dep_graph, certificate,
                file_contents=file_contents,
                gold_diff=gold_diff,
                test_diff=test_diff,
                repo_root=repo_dir
            )
            instances.append(instance)

            inst_path = out_dir / f"{instance.instance_id}.json"
            inst_path.write_text(instance.model_dump_json(indent=2) + "\n")

    console.print(f"\n[green]Extracted {len(instances)} task instances[/green]")
    console.print(f"Saved to {out_dir}/")

    summary = {
        "repo": repo,
        "total_prs_analyzed": len(candidates),
        "instances_extracted": len(instances),
        "by_task_type": {},
        "by_difficulty": {"low": 0, "medium": 0, "high": 0},
    }
    for inst in instances:
        tt = inst.task_type.value
        summary["by_task_type"][tt] = summary["by_task_type"].get(tt, 0) + 1
        if inst.difficulty_score < 0.4:
            summary["by_difficulty"]["low"] += 1
        elif inst.difficulty_score < 0.7:
            summary["by_difficulty"]["medium"] += 1
        else:
            summary["by_difficulty"]["high"] += 1

    summary_path = out_dir / f"{owner}__{name}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    console.print(f"Summary: {json.dumps(summary, indent=2)}")


if __name__ == "__main__":
    main()
