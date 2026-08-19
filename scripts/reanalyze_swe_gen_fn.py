"""Re-analyze swe_gen_fn instances to measure graph-distance recovery."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

# Reuse the robust reanalysis logic from reanalyze_ahlhbench.py
from scripts.reanalyze_ahlhbench import _process_instance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    target_dir = DATA_DIR / "ahlhbench_swe_gen" / "swe_gen_fn"
    if not target_dir.is_dir():
        print(f"Directory not found: {target_dir}", flush=True)
        return

    analyzer = DependencyAnalyzer()
    certifier = DifficultyCertifier()
    builder = TaskBuilder()
    graph_cache: dict[Path, Any] = {}

    instance_paths = sorted(target_dir.glob("*.json"))
    print(f"Re-analyzing {len(instance_paths)} instances from {target_dir.name}\n", flush=True)

    before_unresolved = 0
    after_unresolved = 0
    recovered = 0
    lost = 0
    skipped = 0
    failures = 0

    for idx, path in enumerate(instance_paths, 1):
        try:
            raw = json.loads(path.read_text())
            old_gd = raw.get("difficulty", {}).get("graph_distance", -1)
            if old_gd == -1:
                before_unresolved += 1

            did_update, did_skip = _process_instance(
                path, analyzer, certifier, builder, graph_cache
            )
            if did_skip:
                skipped += 1
                continue

            new_inst = LongContextInstance.model_validate_json(path.read_text())
            new_sa = new_inst.difficulty_certificate.static_analysis if new_inst.difficulty_certificate else None
            new_gd = new_sa.graph_distance if new_sa else -1
            if new_gd == -1:
                after_unresolved += 1
            if old_gd == -1 and new_gd != -1:
                recovered += 1
            if old_gd != -1 and new_gd == -1:
                lost += 1

            if idx % 50 == 0:
                print(
                    f"  [{idx}/{len(instance_paths)}] "
                    f"before_unres={before_unresolved} after_unres={after_unresolved} "
                    f"recovered={recovered} lost={lost} skipped={skipped} failures={failures}",
                    flush=True,
                )
        except Exception as e:
            failures += 1
            print(f"  [{idx}] {path.stem}: failure {e}", flush=True)

    print(
        f"\nDone. before_unres={before_unresolved} after_unres={after_unresolved} "
        f"recovered={recovered} lost={lost} skipped={skipped} failures={failures}",
        flush=True,
    )


if __name__ == "__main__":
    main()
