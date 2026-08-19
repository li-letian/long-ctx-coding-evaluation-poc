"""Summarize AHLHBench cross-benchmark processing results.

Reads summary.json files from data/ahlhbench_*/ directories and prints a
consolidated Markdown table for reports.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def main() -> None:
    summaries = sorted(DATA_DIR.glob("ahlhbench_*/summary.json"))
    if not summaries:
        print("No summary.json files found.")
        return

    rows = []
    total_instances = 0
    total_quality = 0
    for path in summaries:
        data = json.loads(path.read_text())
        name = data.get("dataset_name", path.parent.name)
        inst = data.get("total_instances", 0)
        qual = data.get("quality_long_tasks", 0)
        rate = f"{qual / inst * 100:.1f}%" if inst else "N/A"
        langs = ", ".join(f"{k}: {v}" for k, v in data.get("by_language", {}).items())
        rows.append((name, inst, qual, rate, langs))
        total_instances += inst
        total_quality += qual

    print("| Source | Processed | Quality long tasks (score ≥ 4) | Rate | Languages |")
    print("|---|---|---|---|---|")
    for r in rows:
        print(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    print(f"| **Total** | **{total_instances}** | **{total_quality}** | **{total_quality/total_instances*100:.1f}%** | |")


if __name__ == "__main__":
    main()
