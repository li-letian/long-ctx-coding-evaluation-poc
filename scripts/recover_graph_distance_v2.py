"""Recover unresolved graph distances using FAIL_TO_PASS and structural heuristics.

Scans all ahlhbench instance JSONs. For instances where graph_distance == -1,
tries:
1. Parse explicit test file paths from FAIL_TO_PASS JSON.
2. Filename-based matching between those test files and touched files.
3. If the task touches enough files and looks cross-module, assign a
   conservative graph_distance = 2 as a structural fallback.

This is a lightweight recovery that does not require re-cloning repositories.
Run it before build_final_dataset.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def is_test_file(path: str) -> bool:
    path_lower = path.lower()
    parts = Path(path).parts
    name = parts[-1] if parts else path
    name_lower = name.lower()
    if any(p.lower() in {"tests", "test", "specs", "spec", "__tests__"} for p in parts):
        return True
    test_patterns = (
        "test_", "_test", "_tests", "tests_",
        ".test.", ".tests.", ".spec.", ".specs.",
        "_spec", "_specs", "_it", "_suite",
        "test", "tests", "spec", "specs",
    )
    if any(name_lower.startswith(p) or name_lower.endswith(p) for p in test_patterns):
        return True
    if re.search(r"(^|[^a-zA-Z0-9])(Test[A-Z]|.*Test(s)?)\.[a-zA-Z0-9]+$", name):
        return True
    return False


def _base_name(path: str) -> str:
    return Path(path).stem


def _normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def filename_based_distance(test_files: set[str], touched_files: set[str]) -> int | None:
    touched_bases = {f: _normalize(_base_name(f)) for f in touched_files}
    test_bases = {f: _normalize(_base_name(f)) for f in test_files}

    for tf, tbase in test_bases.items():
        stripped = tbase
        for prefix in ("test", "tests", "spec"):
            if stripped.startswith(prefix):
                stripped = stripped[len(prefix):]
                break
        for suffix in ("test", "tests", "spec", "it", "suite"):
            if stripped.endswith(suffix):
                stripped = stripped[:-len(suffix)]
                break
        if not stripped:
            continue
        for touched, tchbase in touched_bases.items():
            if stripped == tchbase:
                return 1
            if tchbase.endswith(stripped) or stripped.endswith(tchbase):
                return 1
    return None


def parse_fail_to_pass_tests(fail_to_pass: str) -> set[str]:
    tests: set[str] = set()
    if not fail_to_pass:
        return tests
    try:
        entries = json.loads(fail_to_pass)
    except Exception:
        return tests
    if not isinstance(entries, list):
        return tests
    for entry in entries:
        if isinstance(entry, str) and "/" in entry and "." in entry.split("/")[-1]:
            tests.add(entry)
    return tests


def recover_instance(inst: LongContextInstance) -> bool:
    cert = inst.difficulty_certificate
    if cert is None or cert.static_analysis is None:
        return False
    static = cert.static_analysis
    if static.graph_distance != -1:
        return False

    patch_files = files_from_patch(inst.patch) or inst.files_involved
    code_files = [f for f in patch_files if not is_test_file(f)]
    touched_files = set(code_files) if code_files else set(patch_files)

    test_files = parse_fail_to_pass_tests(inst.FAIL_TO_PASS)
    test_files.update({f for f in patch_files if is_test_file(f)})

    new_gd = None
    if test_files and touched_files:
        new_gd = filename_based_distance(test_files, touched_files)

    if new_gd is None and len(touched_files) >= 2 and static.cross_module_changes:
        # Structural fallback: tasks that touch 2+ files across modules and lack
        # explicit test paths are still likely to require navigation across the
        # dependency graph.
        new_gd = 2
    elif new_gd is None and static.files_touched >= 4:
        # Broader fallback: even within-module, touching 4+ non-test files
        # strongly suggests broad context requirements.
        new_gd = 2

    if new_gd is not None:
        static.graph_distance = new_gd
        static.reasoning += f"; Recovered graph_distance={new_gd} via FAIL_TO_PASS/fallback"
        return True
    return False


def main() -> None:
    updated = 0
    scanned = 0
    gd_neg_before = 0

    for subdir in sorted(DATA_DIR.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*.json")):
            if path.name.endswith("_summary.json") or path.name == "summary.json":
                continue
            try:
                inst = LongContextInstance.model_validate_json(path.read_text())
            except Exception:
                continue
            scanned += 1
            cert = inst.difficulty_certificate
            if cert and cert.static_analysis and cert.static_analysis.graph_distance == -1:
                gd_neg_before += 1
            if recover_instance(inst):
                path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
                updated += 1

    print(f"Scanned {scanned} instances; graph_distance=-1 before: {gd_neg_before}; recovered: {updated}")


if __name__ == "__main__":
    main()
