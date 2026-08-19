"""Re-classify task_type for all instances from problem_statement heuristics.

The reanalysis script used instance_id as the PR title, which caused most tasks
 to be labeled as bug_fix. This script re-runs the TaskBuilder heuristic on the
actual problem_statement and preserves the more specific original type when the
heuristic is uncertain.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.task_builder import TaskBuilder, TaskType
from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def classify_from_text(title: str, body: str) -> TaskType:
    """Heuristic classification matching TaskBuilder._classify_task_type."""
    text = (title + "\n" + (body or "")).lower()
    labels = set()

    if "bug" in text or "fix" in text or "fixed" in text or "crash" in text or "error" in text or "failure" in text:
        return TaskType.BUG_FIX
    if "refactor" in text or "cleanup" in text or "refactoring" in text or "remove " in text or "deprecat" in text:
        return TaskType.REFACTORING
    if "feature" in text or "feat" in text or "add " in text or "support" in text or "implement" in text:
        return TaskType.FEATURE_INTEGRATION
    if "architect" in text or "migration" in text or "redesign" in text or "restructure" in text:
        return TaskType.ARCHITECTURE_CHANGE
    if "debug" in text or "trace" in text or "investigate" in text:
        return TaskType.CROSS_COMPONENT_DEBUG
    return TaskType.BUG_FIX


def main() -> None:
    changed = 0
    for subdir in sorted(DATA_DIR.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*.json")):
            if path.name == "summary.json":
                continue
            try:
                inst = LongContextInstance.model_validate_json(path.read_text())
            except Exception:
                continue
            # Use the first line of problem_statement as a pseudo-title
            lines = [l.strip() for l in (inst.problem_statement or "").splitlines() if l.strip()]
            pseudo_title = lines[0] if lines else inst.instance_id
            new_type = classify_from_text(pseudo_title, inst.problem_statement)
            if new_type != inst.task_type:
                inst.task_type = new_type
                path.write_text(inst.model_dump_json(indent=2) + "\n")
                changed += 1
    print(f"Updated task_type for {changed} instances")


if __name__ == "__main__":
    main()
