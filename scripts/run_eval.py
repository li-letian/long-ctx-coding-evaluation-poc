"""CLI: Run Gemini CLI evaluation on extracted task instances."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance, EvalMode
from pipeline.gemini_adapter import GeminiCLIAdapter
from pipeline.agentic_runner import AgenticRunner
from pipeline.swebench_harness import SWEBenchHarness
from pipeline.reporter import Reporter


console = Console()


@click.command()
@click.argument("instances_dir", type=click.Path(exists=True))
@click.option("--mode", type=click.Choice(["agentic", "direct_patch"]), default="agentic")
@click.option("--model", default="gemini-2.5-pro", help="Model name for reporting")
@click.option("--gemini-cli", default="gemini", help="Path to Gemini CLI binary")
@click.option("--output-dir", default="data/eval_results", help="Output directory")
@click.option("--timeout", default=300, help="Timeout per instance (seconds)")
def main(
    instances_dir: str,
    mode: str,
    model: str,
    gemini_cli: str,
    output_dir: str,
    timeout: int,
) -> None:
    """Run evaluation on instances from INSTANCES_DIR."""
    console.print(f"[bold]Evaluation Pipeline — {mode} mode[/bold]\n")

    inst_dir = Path(instances_dir)
    out_dir = Path(output_dir)

    instances = []
    for f in sorted(inst_dir.glob("*.json")):
        if f.name.endswith("_summary.json"):
            continue
        data = json.loads(f.read_text())
        instances.append(LongContextInstance(**data))

    console.print(f"Loaded {len(instances)} instances")

    eval_mode = EvalMode(mode)
    adapter = GeminiCLIAdapter(gemini_cli_path=gemini_cli, timeout=timeout)
    runner = AgenticRunner(adapter, out_dir, model_name=model)

    console.print("Running evaluation...")
    results = runner.run_batch(instances)

    harness = SWEBenchHarness(use_docker=False)
    results = harness.grade_batch(instances, results)

    reporter = Reporter(model_name=model, eval_mode=eval_mode)
    report = reporter.generate_report(instances, results)

    report_path = out_dir / "report.json"
    reporter.save_report(report, report_path)

    console.print(f"\n[bold green]Evaluation complete[/bold green]")
    console.print(f"Resolution rate: {report['summary']['resolution_rate']:.1%}")
    console.print(f"Report saved to {report_path}")


if __name__ == "__main__":
    main()
