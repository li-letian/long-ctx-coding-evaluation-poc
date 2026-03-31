"""CLI: Generate failure analysis and visualizations from evaluation results."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.failure_taxonomy import generate_failure_report
from analysis.visualize import ResultVisualizer


console = Console()


@click.command()
@click.argument("report_path", type=click.Path(exists=True))
@click.option("--comparison", default=None, type=click.Path(exists=True),
              help="Optional comparison_report.json for multi-model charts")
@click.option("--output-dir", default="data/analysis", help="Output directory for charts")
def main(report_path: str, comparison: str | None, output_dir: str) -> None:
    """Analyze evaluation results and generate visualizations.

    REPORT_PATH is the path to a baseline_report.json or report.json file.
    """
    console.print("[bold]Baseline Analysis & Visualization[/bold]\n")

    report = json.loads(Path(report_path).read_text())

    console.print(f"Model: {report.get('model', 'unknown')}")
    console.print(f"Mode: {report.get('eval_mode', 'unknown')}")

    summary = report.get("summary", {})
    console.print(f"Total instances: {summary.get('total_instances', 0)}")
    console.print(f"Resolved: {summary.get('resolved', 0)}")
    console.print(f"Resolution rate: {summary.get('resolution_rate', 0):.1%}")
    console.print(f"Total cost: ${summary.get('total_cost_usd', 0):.2f}\n")

    # Failure distribution table
    dist = report.get("failure_distribution", {})
    if dist:
        table = Table(title="Failure Mode Distribution")
        table.add_column("Category", style="bold")
        table.add_column("Count", justify="right")
        table.add_column("Fraction", justify="right")
        total_failures = sum(v for k, v in dist.items() if k != "success")
        for cat, count in sorted(dist.items()):
            frac = count / max(total_failures, 1) if cat != "success" else "-"
            table.add_row(
                cat.replace("_", " ").title(),
                str(count),
                f"{frac:.1%}" if isinstance(frac, float) else frac,
            )
        console.print(table)

    # Context bracket table
    by_bracket = report.get("by_context_bracket", {})
    if by_bracket:
        console.print()
        table = Table(title="Resolution Rate by Context Length")
        table.add_column("Bracket")
        table.add_column("Total", justify="right")
        table.add_column("Resolved", justify="right")
        table.add_column("Rate", justify="right", style="green")
        for bracket in ["32K", "64K", "128K", "256K", "512K", "1M"]:
            if bracket in by_bracket:
                b = by_bracket[bracket]
                table.add_row(bracket, str(b["total"]), str(b["resolved"]), f"{b['rate']:.1%}")
        console.print(table)

    # Per-instance summary table
    results = report.get("results", [])
    if results:
        console.print()
        table = Table(title="Per-Instance Summary")
        table.add_column("Instance", style="bold")
        table.add_column("Language")
        table.add_column("Bracket")
        table.add_column("Difficulty", justify="right")
        table.add_column("Turns", justify="right")
        table.add_column("Cost", justify="right")
        table.add_column("Status")
        for r in results:
            traj = r.get("trajectory_summary", {})
            status = "[green]Resolved[/green]" if r.get("resolved") else (
                f"[red]{r.get('failure_category', 'failed').replace('_', ' ').title()}[/red]"
            )
            table.add_row(
                r["instance_id"].split("__")[-1][:20],
                r.get("language", "?"),
                r.get("context_bracket", "?"),
                f"{r.get('difficulty_score', 0):.2f}",
                str(traj.get("total_turns", "-")),
                f"${r.get('cost_usd', 0):.2f}",
                status,
            )
        console.print(table)

    # Generate single-report charts
    out = Path(output_dir)
    visualizer = ResultVisualizer(out)
    chart_paths = visualizer.plot_all(report)
    console.print(f"\n[green]Generated {len(chart_paths)} single-report charts in {out}/[/green]")
    for p in chart_paths:
        console.print(f"  {p.name}")

    # Generate comparison charts if provided
    if comparison:
        console.print()
        comp_report = json.loads(Path(comparison).read_text())
        comp_paths = visualizer.plot_all_comparison(comp_report)
        console.print(f"[green]Generated {len(comp_paths)} comparison charts in {out}/[/green]")
        for p in comp_paths:
            console.print(f"  {p.name}")


if __name__ == "__main__":
    main()
