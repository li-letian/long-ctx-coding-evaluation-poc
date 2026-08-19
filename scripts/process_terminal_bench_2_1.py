"""Process Terminal-Bench 2.1 into AHLHBench LongContextInstance records.

Terminal-Bench 2.1 (https://github.com/harbor-framework/terminal-bench-2-1) is a
Harbor-native terminal-agent benchmark with 89 tasks. It is a verified update of
Terminal-Bench 2.0: 26 tasks were modified to fix bugs, adjust timeouts/resources,
and reduce reward-hacking, but the task set remains 89 instances.

This script is a thin adapter over the generic Harbor-native processor; it exists
so the benchmark can be re-processed independently of FrontierSWE, SWE-Marathon,
etc. The emitted records land in ``data/ahlhbench_terminal_bench_2_1/``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from process_harbor_native import _build_one  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = PROJECT_ROOT / "data"
SOURCE_DIR = Path(os.environ.get(
    "TERMINAL_BENCH_2_1_ROOT",
    PROJECT_ROOT / "data" / "sources" / "terminal-bench-2-1" / "tasks",
))
SOURCE_NAME = "terminal_bench_2_1"


def main() -> int:
    if not SOURCE_DIR.is_dir():
        print(
            f"Source directory not found: {SOURCE_DIR}\n"
            "Clone Terminal-Bench 2.1 first:\n"
            "  git clone --depth 1 https://github.com/harbor-framework/terminal-bench-2-1.git "
            "data/sources/terminal-bench-2-1"
        )
        return 1

    output_dir = OUTPUT_ROOT / f"ahlhbench_{SOURCE_NAME}"
    output_dir.mkdir(parents=True, exist_ok=True)

    emitted = 0
    for task_dir in sorted(SOURCE_DIR.iterdir()):
        if not task_dir.is_dir():
            continue
        inst = _build_one(SOURCE_NAME, task_dir)
        if inst is None:
            continue
        out_path = output_dir / f"{inst.instance_id}.json"
        out_path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
        emitted += 1

    print(f"{SOURCE_NAME}: emitted {emitted} instances to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
