"""Run all custom PR extractions and rebuild the dataset."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from rich.console import Console

console = Console()

import os

def run_cmd(args: list[str]) -> bool:
    console.print(f"\n[bold blue]Running: {' '.join(args)}[/bold blue]")
    env = os.environ.copy()
    env["ALL_PROXY"] = ""
    env["all_proxy"] = ""
    try:
        subprocess.run(args, env=env, check=True)
        return True
    except Exception as e:
        console.print(f"[red]Error running command: {e}[/red]")
        return False

def main() -> None:
    python_bin = sys.executable

    # 1. Clean extracted tasks
    extracted_dir = Path("data/extracted")
    if extracted_dir.exists():
        for f in extracted_dir.glob("*.json"):
            f.unlink()
    
    # 2. Run custom extractions
    repos = [
        ("pallets/flask", "5"),
        ("psf/requests", "5"),
        ("expressjs/express", "5"),
        ("react/react", "10"),
    ]
    
    for repo, max_prs in repos:
        args = [python_bin, "scripts/extract_tasks.py", repo, "--max-prs", max_prs]
        run_cmd(args)
        
    # 3. Rebuild ahlhbench
    args = [python_bin, "scripts/build_ahlhbench.py"]
    run_cmd(args)

if __name__ == "__main__":
    main()
