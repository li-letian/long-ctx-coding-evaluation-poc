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
from extractor.difficulty_certifier import DifficultyCertifier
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
        certifier = DifficultyCertifier()
        builder = TaskBuilder()

        console.print(f"Mining PRs (min {min_files} changed files)...")
        candidates = miner.mine(owner, name, min_changed_files=min_files, max_pages=max_prs // 10)

        console.print(f"Found {len(candidates)} candidate PRs\n")

        instances: list[LongContextInstance] = []
        for cand in track(candidates, description="Analyzing candidates..."):
            file_contents = {f["filename"]: "" for f in cand.files}

            dep_graph = analyzer.analyze_files(file_contents)
            certificate = certifier.certify(cand, dep_graph)

            if certificate.overall_score < 0.3:
                continue

            instance = builder.build(cand, dep_graph, certificate)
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
