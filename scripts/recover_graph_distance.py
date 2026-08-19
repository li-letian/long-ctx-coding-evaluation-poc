"""Recover unresolved graph distances using filename-based fallback.

Many instances have graph_distance == -1 because the test patch only contains
added lines, so the dependency analyzer cannot reconstruct the test file's full
imports. This script applies the DifficultyCertifier's filename-based fallback
to those instances without re-cloning repositories.

Usage:
    python3 scripts/recover_graph_distance.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance
from extractor.difficulty_certifier import DifficultyCertifier

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def is_test_file(path: str) -> bool:
    """Broad test-file detection matching the certifier's logic."""
    path_lower = path.lower()
    parts = Path(path).parts
    if any(p.lower() in {"tests", "test", "specs", "spec", "__tests__"} for p in parts):
        return True
    name_lower = parts[-1].lower() if parts else path_lower
    test_patterns = (
        "test_", "_test", "_tests", "tests_",
        ".test.", ".tests.", ".spec.", ".specs.",
        "_spec", "_specs", "_it", "_suite",
        "test", "tests", "spec", "specs",
    )
    if any(name_lower.startswith(p) or name_lower.endswith(p) for p in test_patterns):
        return True
    import re
    if re.search(r"(^|[^a-zA-Z0-9])(Test[A-Z]|.*Test(s)?)\.[a-zA-Z0-9]+$", parts[-1] if parts else path):
        return True
    return False


def recover_one(inst: LongContextInstance) -> bool:
    """Apply filename-based fallback if graph_distance is -1. Returns True if changed."""
    cert = inst.difficulty_certificate
    if cert is None or cert.static_analysis is None:
        return False
    static = cert.static_analysis
    if static.graph_distance != -1:
        return False

    # Reconstruct test/touched file sets from the instance and stored graph
    files_involved = set(inst.files_involved or [])
    touched_files = {f for f in files_involved if not is_test_file(f)}
    if not touched_files:
        touched_files = files_involved

    graph_nodes = set()
    if inst.dependency_graph:
        for edge in inst.dependency_graph.edges:
            graph_nodes.add(edge.source)
            graph_nodes.add(edge.target)

    test_files = {f for f in graph_nodes if is_test_file(f)}
    # Also include files that look like tests from files_involved / patch
    for f in files_involved:
        if is_test_file(f):
            test_files.add(f)

    if not test_files or not touched_files:
        return False

    fallback_gd = DifficultyCertifier._filename_based_graph_distance(test_files, touched_files)
    if fallback_gd is None:
        return False

    static.graph_distance = fallback_gd
    if static.reasoning and "Graph distance" not in static.reasoning:
        static.reasoning = f"{static.reasoning}; Filename-based graph distance ({fallback_gd})"
    elif "Graph distance" not in static.reasoning:
        static.reasoning = f"Filename-based graph distance ({fallback_gd})"
    return True


def main() -> None:
    changed = 0
    unchanged = 0
    failures = 0

    for subdir in sorted(DATA_DIR.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*.json")):
            if path.name.endswith("_summary.json") or path.name == "summary.json":
                continue
            try:
                inst = LongContextInstance.model_validate_json(path.read_text())
            except Exception as e:
                failures += 1
                continue
            if recover_one(inst):
                path.write_text(inst.model_dump_json(indent=2) + "\n")
                changed += 1
            else:
                unchanged += 1

    print(f"Updated {changed} instances; {unchanged} unchanged; {failures} failures")


if __name__ == "__main__":
    main()
