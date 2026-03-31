"""Build a real-source dataset snapshot from SWE-bench Verified.

Pulls real SWE-bench data from HuggingFace, selects multi-file instances,
and exports only source-backed fields plus deterministic patch-derived metadata.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from datasets import load_dataset

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OUT_INSTANCES = DATA_DIR / "real_instances"
OUT_RESULTS = DATA_DIR / "sample_results"

def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def main() -> None:
    print("Loading SWE-bench Verified from HuggingFace...")
    ds = load_dataset("princeton-nlp/SWE-bench_Verified", split="test")
    print(f"  Total instances: {len(ds)}")

    # Filter: multi-file patches (genuinely cross-file)
    multi_file = []
    for row in ds:
        patch = row.get("patch", "")
        files = files_from_patch(patch)
        if len(files) >= 2:
            multi_file.append(row)

    print(f"  Multi-file instances (files >= 2): {len(multi_file)}")

    # Select diverse subset: pick up to 50, spread across repos
    repo_buckets: dict[str, list] = defaultdict(list)
    for row in multi_file:
        repo_buckets[row["repo"]].append(row)

    selected = []
    for repo in sorted(repo_buckets, key=lambda r: -len(repo_buckets[r])):
        bucket = repo_buckets[repo]
        bucket.sort(key=lambda r: -len(files_from_patch(r["patch"])))
        take = min(5, len(bucket))
        selected.extend(bucket[:take])
        if len(selected) >= 50:
            break
    selected = selected[:50]
    print(f"  Selected instances: {len(selected)} from {len(set(r['repo'] for r in selected))} repos")

    # Convert to our schema
    OUT_INSTANCES.mkdir(parents=True, exist_ok=True)
    instances_meta = []

    for row in selected:
        patch = row.get("patch", "")
        test_patch = row.get("test_patch", "")
        files = files_from_patch(patch)

        ftf = json.loads(row.get("FAIL_TO_PASS", "[]"))
        ptp = json.loads(row.get("PASS_TO_PASS", "[]"))

        instance = {
            "instance_id": row["instance_id"],
            "repo": row["repo"],
            "base_commit": row.get("base_commit", ""),
            "problem_statement": row.get("problem_statement", "")[:2000],
            "patch": patch,
            "test_patch": test_patch,
            "FAIL_TO_PASS": row.get("FAIL_TO_PASS", "[]"),
            "PASS_TO_PASS": row.get("PASS_TO_PASS", "[]"),
            "version": row.get("version", ""),
            "environment_setup_commit": row.get("environment_setup_commit", ""),
            "hints_text": row.get("hints_text", ""),
            "created_at": row.get("created_at", ""),
            "files_involved": files,
        }

        safe_name = row["instance_id"].replace("/", "__").replace(".", "_")
        out_path = OUT_INSTANCES / f"{safe_name}.json"
        out_path.write_text(json.dumps(instance, indent=2) + "\n")

        instances_meta.append({
            "instance_id": row["instance_id"],
            "repo": row["repo"],
            "base_commit": row.get("base_commit", ""),
            "created_at": row.get("created_at", ""),
            "files_involved": files,
            "files_involved_count": len(files),
            "fail_to_pass_count": len(ftf),
            "pass_to_pass_count": len(ptp),
        })

    print(f"\n  Wrote {len(instances_meta)} instance files to {OUT_INSTANCES}/")

    # Build a real dataset summary report
    repo_counts = Counter(m["repo"] for m in instances_meta)
    file_count_hist = Counter(m["files_involved_count"] for m in instances_meta)

    report = {
        "dataset_source": "SWE-bench Verified (princeton-nlp/SWE-bench_Verified)",
        "total_instances": len(instances_meta),
        "selection_criteria": "Multi-file patches (>= 2 files touched), up to 5 per repo, top 50",
        "repos_covered": len(repo_counts),
        "repo_distribution": dict(repo_counts.most_common(20)),
        "instances": instances_meta,
        "statistics": {
            "avg_files_involved": round(
                sum(m["files_involved_count"] for m in instances_meta) / len(instances_meta), 1
            ),
            "max_files_involved": max(m["files_involved_count"] for m in instances_meta),
            "avg_fail_to_pass_count": round(
                sum(m["fail_to_pass_count"] for m in instances_meta) / len(instances_meta), 1
            ),
            "avg_pass_to_pass_count": round(
                sum(m["pass_to_pass_count"] for m in instances_meta) / len(instances_meta), 1
            ),
            "files_involved_distribution": {
                str(k): v for k, v in sorted(file_count_hist.items())
            },
        },
    }

    OUT_RESULTS.mkdir(parents=True, exist_ok=True)
    report_path = OUT_RESULTS / "real_dataset_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"  Wrote dataset report to {report_path}")

    print("\n=== Dataset Statistics ===")
    print(f"  Instances: {len(instances_meta)}")
    print(f"  Repos: {len(repo_counts)}")
    print(f"  Avg files involved: {report['statistics']['avg_files_involved']}")
    print(f"  Max files involved: {report['statistics']['max_files_involved']}")
    print(f"  Avg FAIL_TO_PASS count: {report['statistics']['avg_fail_to_pass_count']}")
    print(f"  Avg PASS_TO_PASS count: {report['statistics']['avg_pass_to_pass_count']}")


if __name__ == "__main__":
    main()
