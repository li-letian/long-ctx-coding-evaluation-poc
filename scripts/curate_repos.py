"""CLI: Score and select candidate repositories for the benchmark."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from curator.github_client import GitHubClient
from curator.repo_registry import RepoRegistry


console = Console()


@click.command()
@click.option("--token", envvar="GITHUB_TOKEN", default="", help="GitHub API token")
@click.option("--top", default=10, help="Show top N repos")
@click.option("--output", default="data/repos_scored.json", help="Output path")
def main(token: str, top: int, output: str) -> None:
    """Score and rank candidate repositories for benchmark curation."""
    console.print("[bold]Repository Curation Pipeline[/bold]\n")

    registry = RepoRegistry()
    console.print(f"Loaded {len(registry)} seed repositories")

    with GitHubClient(token=token) as client:
        console.print("Scoring repositories (fetching GitHub metadata)...\n")
        scores = registry.score_all(client, verbose=True)

    table = Table(title=f"Top {top} Repositories by Composite Score")
    table.add_column("Rank", style="dim")
    table.add_column("Repository", style="bold")
    table.add_column("Language")
    table.add_column("Size", justify="right")
    table.add_column("Stars", justify="right")
    table.add_column("Languages")
    table.add_column("Score", justify="right", style="green")

    for i, entry in enumerate(registry.top_n(top), 1):
        s = entry.score
        table.add_row(
            str(i),
            entry.full_name,
            entry.language,
            f"{s.details.get('size_kb', 0):,} KB",
            f"{s.details.get('stars', 0):,}",
            ", ".join(s.details.get("significant_languages", [])[:4]),
            f"{s.composite:.3f}",
        )

    console.print(table)

    out_path = Path(output)
    registry.save(out_path)
    console.print(f"\nSaved scored registry to {out_path}")


if __name__ == "__main__":
    main()
