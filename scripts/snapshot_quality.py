"""Snapshot current quality long-task counts across all AHLHBench sources.

Uses the same composite score formula as build_final_dataset.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def composite_score(inst: LongContextInstance) -> int:
    cert = inst.difficulty_certificate
    if cert is None or cert.static_analysis is None:
        return 0
    s = cert.static_analysis
    score = 0
    gd = s.graph_distance
    if gd >= 3:
        score += 3
    elif gd >= 2:
        score += 2
    entropy = s.change_entropy
    if entropy > 1.0:
        score += 2
    elif entropy > 0.5:
        score += 1
    coupling = s.afferent_coupling + s.efferent_coupling
    if coupling >= 10:
        score += 3
    elif coupling >= 3:
        score += 2
    if s.files_touched >= 5:
        score += 1
    tokens = inst.num_context_tokens
    if tokens > 128_000:
        score += 3
    elif tokens > 64_000:
        score += 2
    elif tokens > 32_000:
        score += 1
    return score


def source_from_path(path: Path) -> str:
    # Strip data/ prefix. Most sources are flat under ahlhbench_<source>.
    # SWE-gen is nested: data/ahlhbench_swe_gen/swe_gen_js/...
    parts = path.relative_to(DATA_DIR.parent).parts
    for idx, p in enumerate(parts[1:], start=1):
        if p.startswith("ahlhbench_"):
            ancestor = p.replace("ahlhbench_", "")
            if ancestor == "swe_gen" and idx < len(parts) - 1:
                return parts[idx + 1]
            return ancestor
    return path.parent.name


def main() -> None:
    stats: dict[str, dict] = {}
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
            src = source_from_path(path)
            st = stats.setdefault(src, {"total": 0, "quality": 0})
            st["total"] += 1
            if composite_score(inst) >= 4:
                st["quality"] += 1

    total = sum(s["total"] for s in stats.values())
    quality = sum(s["quality"] for s in stats.values())
    print(f"Total instances: {total}")
    print(f"Quality long tasks (composite >= 4): {quality}")
    print(f"Load failures: {failures}")
    print()
    print("Per source:")
    for src in sorted(stats):
        s = stats[src]
        pct = s["quality"] / s["total"] * 100 if s["total"] else 0
        print(f"  {src}: {s['total']:4d} total, {s['quality']:4d} quality ({pct:5.1f}%)")

    snapshot_path = DATA_DIR / "ahlhbench_quality_snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {"total": total, "quality": quality, "by_source": stats, "load_failures": failures},
            indent=2,
        )
        + "\n"
    )
    print(f"\nSnapshot written to {snapshot_path}")


if __name__ == "__main__":
    main()
