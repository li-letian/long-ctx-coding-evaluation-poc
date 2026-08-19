"""Validate the final AHLHBench Harbor package and unified dataset."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS_PATH = ROOT / "data" / "ahlhbench_final" / "tasks.jsonl"
HARBOR_PATH = ROOT / "harbor" / "ahlhbench" / "tasks.jsonl"
META_PATH = ROOT / "harbor" / "ahlhbench" / "adapter_metadata.json"
SUMMARY_PATH = ROOT / "data" / "ahlhbench_final" / "summary.json"

REQUIRED_TASK_KEYS = {
    "instance_id", "repo", "base_commit", "patch", "test_patch",
    "problem_statement", "language", "difficulty",
}


def main() -> int:
    errors = 0

    for label, path in [("tasks", TASKS_PATH), ("harbor", HARBOR_PATH)]:
        if not path.exists():
            print(f"[FAIL] {label} package missing: {path}")
            errors += 1
            continue
        count = 0
        seen: set[str] = set()
        bad_keys: list[str] = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as e:
                    print(f"[FAIL] {label} JSON parse error at line {count+1}: {e}")
                    errors += 1
                    continue
                count += 1
                iid = rec.get("instance_id")
                if not iid:
                    bad_keys.append(f"line {count}: missing instance_id")
                elif iid in seen:
                    bad_keys.append(f"line {count}: duplicate instance_id {iid}")
                else:
                    seen.add(iid)
                missing = REQUIRED_TASK_KEYS - set(rec.keys())
                if missing:
                    bad_keys.append(f"{iid or 'unknown'} missing {missing}")
        print(f"[OK] {label}: {count} records, {len(seen)} unique instance_ids")
        if bad_keys:
            for msg in bad_keys[:10]:
                print(f"  [WARN] {msg}")
            if len(bad_keys) > 10:
                print(f"  ... and {len(bad_keys) - 10} more issues")

    if META_PATH.exists():
        meta = json.loads(META_PATH.read_text())
        required_meta = {"adapter_name", "version", "total_instances", "format"}
        missing = required_meta - set(meta.keys())
        if missing:
            print(f"[FAIL] adapter metadata missing keys: {missing}")
            errors += 1
        else:
            print(f"[OK] adapter metadata: {meta.get('adapter_name')} v{meta.get('version')}, {meta.get('total_instances')} instances")
    else:
        print(f"[FAIL] adapter metadata missing: {META_PATH}")
        errors += 1

    if SUMMARY_PATH.exists():
        summary = json.loads(SUMMARY_PATH.read_text())
        required_summary = {"total_instances", "quality_long_tasks", "probed_instances", "probe_hard", "by_source", "by_language"}
        missing = required_summary - set(summary.keys())
        if missing:
            print(f"[FAIL] summary missing keys: {missing}")
            errors += 1
        else:
            print(f"[OK] summary: total={summary['total_instances']}, quality={summary['quality_long_tasks']}, "
                  f"probed={summary['probed_instances']}, hard={summary['probe_hard']}, "
                  f"sources={len(summary['by_source'])}, languages={len(summary['by_language'])}")
    else:
        print(f"[FAIL] summary missing: {SUMMARY_PATH}")
        errors += 1

    if errors:
        print(f"\nValidation failed with {errors} error(s).")
        return 1
    print("\nValidation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
