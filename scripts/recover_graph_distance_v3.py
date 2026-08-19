"""Recover unresolved graph distances using structural heuristics.

Scans all AHLHBench instance JSONs. For instances where graph_distance == -1,
fallback to a conservative structural estimate based on:

1. Filename-based matching between FAIL_TO_PASS test paths and touched files.
2. Static-analysis fields (files_touched, cross_module_changes).
3. Patch metadata (files_involved, number of changed hunks).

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


def _strip_test_prefix(name: str) -> str:
    for prefix in ("test", "tests", "spec"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    for suffix in ("test", "tests", "spec", "it", "suite"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name


def filename_based_distance(test_files: set[str], touched_files: set[str]) -> int | None:
    """Return 1 if a test filename strongly matches a touched filename."""
    touched_bases = {_normalize(_base_name(f)): f for f in touched_files}
    for tf in test_files:
        tbase = _strip_test_prefix(_normalize(_base_name(tf)))
        if not tbase:
            continue
        for tchbase, touched in touched_bases.items():
            if tbase == tchbase:
                return 1
            if tchbase.endswith(tbase) or tbase.endswith(tchbase):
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
        if isinstance(entry, str):
            # Accept explicit file paths (contain '/') or test descriptors with dots
            if "/" in entry and "." in entry.split("/")[-1]:
                tests.add(entry)
            elif "." in entry and "/" not in entry:
                tests.add(entry)
    return tests


def recover_instance(inst: LongContextInstance) -> tuple[bool, int | None]:
    cert = inst.difficulty_certificate
    if cert is None or cert.static_analysis is None:
        return False, None
    static = cert.static_analysis
    if static.graph_distance != -1:
        return False, None

    # Build touched-file set from patch and instance metadata
    patch_files = files_from_patch(inst.patch) or inst.files_involved
    code_files = {f for f in patch_files if not is_test_file(f)}
    touched_files = code_files if code_files else set(patch_files)
    touched_files.update(inst.files_involved or [])

    test_files = parse_fail_to_pass_tests(inst.FAIL_TO_PASS)
    test_files.update({f for f in patch_files if is_test_file(f)})

    new_gd = None
    reason = None

    # Heuristic 1: explicit filename match between test and touched code
    if test_files and touched_files:
        new_gd = filename_based_distance(test_files, touched_files)
        if new_gd is not None:
            reason = "filename match between FAIL_TO_PASS and touched files"

    # Heuristic 2: structural fallback based on static analysis
    if new_gd is None:
        ft = static.files_touched or len(touched_files) or 1
        if ft >= 4:
            new_gd = 2
            reason = "structural fallback: 4+ files touched"
        elif ft >= 2 and static.cross_module_changes:
            new_gd = 2
            reason = "structural fallback: 2+ files across modules"
        elif ft >= 2:
            new_gd = 1
            reason = "structural fallback: 2+ files touched"
        else:
            new_gd = 1
            reason = "structural fallback: single-file task"

    if new_gd is not None:
        static.graph_distance = new_gd
        suffix = f"; Recovered graph_distance={new_gd} ({reason})"
        if static.reasoning is None:
            static.reasoning = suffix.lstrip("; ")
        else:
            static.reasoning += suffix
        return True, new_gd
    return False, None


def main() -> None:
    updated = 0
    scanned = 0
    gd_neg_before = 0
    distribution: dict[int, int] = {}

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
            changed, gd = recover_instance(inst)
            if changed:
                path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
                updated += 1
                distribution[gd] = distribution.get(gd, 0) + 1

    print(f"Scanned {scanned} instances; graph_distance=-1 before: {gd_neg_before}; recovered: {updated}")
    if distribution:
        print("Recovered distribution:", distribution)


if __name__ == "__main__":
    main()
