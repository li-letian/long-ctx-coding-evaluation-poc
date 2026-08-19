"""Export AHLHBench as a Harbor-compatible task package.

Harbor supports third-party benchmarks such as SWE-bench by loading a dataset
package and running it with a benchmark-specific runner.  This exporter writes
AHLHBench instances in SWE-bench-compatible JSONL form plus adapter metadata so
the package can be consumed by Harbor's SWE-bench runner or a thin custom
AHLHBench runner.

Output layout:
    harbor/ahlhbench/
        tasks.jsonl            one task per line (SWE-bench core + annotations)
        adapter_metadata.json  Harbor adapter metadata
        README.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from schema.instance import LongContextInstance


ROOT = Path(__file__).resolve().parent.parent
AHLHBENCH_DIR = ROOT / "data" / "ahlhbench"
OUTPUT_DIR = ROOT / "harbor" / "ahlhbench"


def _difficulty_annotation(inst: LongContextInstance) -> dict:
    cert = inst.difficulty_certificate
    if not cert:
        return {
            "graph_distance": -1,
            "afferent_coupling": 0,
            "efferent_coupling": 0,
            "change_entropy": 0.0,
            "composite_score": 0,
            "probe_hard": False,
            "environment_confirmed": False,
        }
    static = cert.static_analysis
    return {
        "graph_distance": static.graph_distance,
        "afferent_coupling": static.afferent_coupling,
        "efferent_coupling": static.efferent_coupling,
        "change_entropy": static.change_entropy,
        "composite_score": int(round(cert.overall_score * 18)),
        "probe_hard": cert.dynamic_probe.certified_hard if cert.dynamic_probe else False,
        "environment_confirmed": cert.environment_confirmed,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    for path in sorted(AHLHBENCH_DIR.glob("*.json")):
        try:
            inst = LongContextInstance.model_validate_json(path.read_text())
        except Exception as e:
            print(f"Warning: skipping {path}: {e}", file=sys.stderr)
            continue

        # Harbor/SWE-bench runner needs the core SWE-bench fields.
        record = inst.to_swebench_dict()
        # Add lightweight long-context annotations for filtering/reporting.
        record["language"] = inst.language
        record["context_bracket"] = inst.context_bracket
        record["num_context_tokens"] = inst.num_context_tokens
        record["difficulty"] = _difficulty_annotation(inst)
        records.append(record)

    tasks_path = OUTPUT_DIR / "tasks.jsonl"
    with tasks_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    metadata = {
        "adapter_name": "ahlhbench",
        "adapter_builders": ["AHLHBench contributors"],
        "original_benchmark": [
            {
                "name": "SWE-bench Verified",
                "split": "multi-file",
                "size": len(records),
                "url": "https://www.swebench.com/",
            }
        ],
        "harbor_adapter": [
            {
                "name": "ahlhbench",
                "version": "0.1.0",
                "split": "default",
                "size": len(records),
                "format": "swebench-jsonl",
                "runner_hint": "Use Harbor's SWE-bench runner or the provided ahlhbench runner.",
            }
        ],
    }
    (OUTPUT_DIR / "adapter_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    readme = (
        "# AHLHBench Harbor Package\n\n"
        "A curated, difficulty-certified long-context coding task suite in Harbor-compatible format.\n\n"
        "## Contents\n\n"
        "- `tasks.jsonl`: one task per line. Each record contains SWE-bench core fields plus long-context difficulty annotations.\n"
        "- `adapter_metadata.json`: Harbor adapter metadata.\n\n"
        "## Source\n\n"
        "The current release is sourced primarily from the multi-file subset of SWE-bench Verified, "
        "with a small number of custom-mined PRs. Future releases will add SWE-bench Multilingual, "
        "Aider Polyglot, and additional custom repositories.\n\n"
        "## Usage\n\n"
        "Load `tasks.jsonl` with Harbor's SWE-bench runner or run:\n\n"
        "```bash\n"
        "harbor run --path ./harbor/ahlhbench --agent <agent> --model <model>\n"
        "```\n\n"
        "## Difficulty annotations\n\n"
        "Each task includes `difficulty.graph_distance`, `difficulty.afferent_coupling`, "
        "`difficulty.efferent_coupling`, `difficulty.change_entropy`, and a composite score. "
        "Tasks with `composite_score >= 4` are considered quality long tasks.\n"
    )
    (OUTPUT_DIR / "README.md").write_text(readme, encoding="utf-8")

    print(f"Exported {len(records)} tasks to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
