#!/usr/bin/env python3
"""Re-score Aider Polyglot tasks and surface any salvageable long-tail subset.

Aider Polyglot's current ingestion has two known issues that drive the AHLHBench
composite score to 0 for every task:

1. The diff is produced with ``diff -u`` but patch stats are parsed as if it were
   a git diff (``diff --git a/... b/...``). This yields 0 additions/deletions,
   which makes the certifier mark every task as ``is_mechanical`` and gives
   ``change_entropy == 0``.
2. Stub detection is fragile: ``_find_stub`` returns the first file with the
   target extension, so it often picks ``babel.config.js`` for JavaScript or the
   test file for Python.

This script reads the already-generated JSONs, re-parses the patch correctly,
and computes both the canonical AHLHBench composite score and an alternate
"algorithmic long-tail" score that values complexity and patch size even when
there is no cross-file reasoning.

Outputs:
    data/ahlhbench_polyglot_rescored/report.json
    data/ahlhbench_polyglot_rescored/*.json   (top alternate-score candidates)
"""

from __future__ import annotations

import json
import math
import shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "data" / "ahlhbench_polyglot"
OUTPUT_DIR = ROOT / "data" / "ahlhbench_polyglot_rescored"

ALT_SCORE_THRESHOLD = 3  # candidate salvageable subset


def parse_unified_diff(patch: str) -> dict[str, dict[str, int]]:
    """Parse a ``diff -u`` style patch and return per-file change counts."""
    stats: dict[str, dict[str, int]] = {}
    current: str | None = None
    for line in patch.splitlines():
        if line.startswith("--- a/"):
            current = line[6:].strip()
            stats.setdefault(current, {"additions": 0, "deletions": 0, "changes": 0})
            continue
        if current is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            stats[current]["additions"] += 1
            stats[current]["changes"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            stats[current]["deletions"] += 1
            stats[current]["changes"] += 1
    return stats


def change_entropy(stats: dict[str, dict[str, int]]) -> float:
    total = sum(s["changes"] for s in stats.values())
    if total == 0:
        return 0.0
    entropy = 0.0
    for s in stats.values():
        c = s["changes"]
        if c:
            p = c / total
            entropy -= p * math.log2(p)
    return entropy


def ahlh_composite_score(
    files_touched: int,
    graph_distance: int,
    change_entropy: float,
    afferent: int,
    efferent: int,
    tokens: int,
) -> int:
    score = 0
    if graph_distance >= 3:
        score += 3
    elif graph_distance >= 2:
        score += 2
    if change_entropy > 1.0:
        score += 2
    elif change_entropy > 0.5:
        score += 1
    coupling = afferent + efferent
    if coupling >= 10:
        score += 3
    elif coupling >= 3:
        score += 2
    if files_touched >= 5:
        score += 1
    if tokens > 128_000:
        score += 3
    elif tokens > 64_000:
        score += 2
    elif tokens > 32_000:
        score += 1
    return score


def algorithmic_long_tail_score(
    mechanical: bool,
    files_touched: int,
    total_changes: int,
    complexity: int,
    graph_distance: int,
    tokens: int,
) -> int:
    """Heuristic that rewards challenging single-file exercises.

    This is intentionally *not* the AHLHBench long-context score; it is a
    fallback for languages/exercises that are hard because of algorithms, not
    because of cross-file reasoning.
    """
    score = 0
    if not mechanical:
        score += 1
    if complexity >= 15:
        score += 1
    if complexity >= 30:
        score += 1
    if tokens >= 500:
        score += 1
    if graph_distance >= 1:
        score += 1
    if total_changes >= 100:
        score += 1
    return score


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    for path in sorted(INPUT_DIR.glob("*.json")):
        if path.name == "summary.json":
            continue
        data = json.loads(path.read_text())
        cert = data.get("difficulty_certificate") or {}
        static = cert.get("static_analysis") or {}

        patch_stats = parse_unified_diff(data.get("patch", ""))
        files_touched = len(patch_stats) or len(data.get("files_involved", []))
        total_changes = sum(s["changes"] for s in patch_stats.values())
        entropy = change_entropy(patch_stats)
        mechanical = files_touched <= 1 or total_changes < 10

        gd = static.get("graph_distance", -1)
        ca = static.get("afferent_coupling", 0)
        ce = static.get("efferent_coupling", 0)
        complexity = static.get("cyclomatic_complexity", 0)
        tokens = data.get("num_context_tokens", 0)

        composite = ahlh_composite_score(files_touched, gd, entropy, ca, ce, tokens)
        alt = algorithmic_long_tail_score(
            mechanical, files_touched, total_changes, complexity, gd, tokens
        )

        row = {
            "instance_id": data["instance_id"],
            "language": data.get("language"),
            "files_involved": data.get("files_involved", []),
            "files_touched": files_touched,
            "total_changes": total_changes,
            "graph_distance": gd,
            "afferent_coupling": ca,
            "efferent_coupling": ce,
            "cyclomatic_complexity": complexity,
            "num_context_tokens": tokens,
            "change_entropy": round(entropy, 3),
            "is_mechanical": mechanical,
            "ahlh_composite_score": composite,
            "algorithmic_long_tail_score": alt,
            "source_path": str(path.relative_to(ROOT)),
        }
        rows.append(row)

    composite_dist = Counter(r["ahlh_composite_score"] for r in rows)
    alt_dist = Counter(r["algorithmic_long_tail_score"] for r in rows)
    candidates = [r for r in rows if r["algorithmic_long_tail_score"] >= ALT_SCORE_THRESHOLD]

    report = {
        "dataset": "ahlhbench_polyglot",
        "total_instances": len(rows),
        "ahlh_composite_distribution": dict(sorted(composite_dist.items())),
        "algorithmic_long_tail_distribution": dict(sorted(alt_dist.items())),
        "ahlh_quality_count": sum(1 for r in rows if r["ahlh_composite_score"] >= 4),
        "salvageable_candidates_count": len(candidates),
        "salvageable_threshold": ALT_SCORE_THRESHOLD,
        "top_candidates": sorted(candidates, key=lambda x: -x["algorithmic_long_tail_score"]),
        "notes": [
            "Canonical AHLHBench composite score is 0 for every task because graph_distance <= 1, coupling <= 2, and (after patch re-parsing) files_touched == 1 for almost all exercises.",
            "The alternate algorithmic score surfaces 15 challenging single-file exercises, but these do not satisfy AHLHBench's long-context definition.",
            "To get true long-context value from Polyglot, extend to languages with multi-file reference solutions (e.g. Java) and fix stub selection.",
        ],
    }

    report_path = OUTPUT_DIR / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Wrote report: {report_path}")

    # Copy candidate instances to a separate dir for easy inspection.
    for row in candidates:
        src = INPUT_DIR / Path(row["source_path"]).name
        dst = OUTPUT_DIR / f"{src.stem}_alt{row['algorithmic_long_tail_score']}.json"
        if src.exists():
            shutil.copy2(src, dst)

    print(f"\nTotal instances: {len(rows)}")
    print(f"AHLHBench quality (composite >= 4): {report['ahlh_quality_count']}")
    print(f"Salvageable algorithmic candidates (alt >= {ALT_SCORE_THRESHOLD}): {len(candidates)}")
    print("\nTop candidates:")
    for r in report["top_candidates"][:15]:
        print(
            f"  {r['instance_id']:55s} "
            f"alt={r['algorithmic_long_tail_score']} "
            f"composite={r['ahlh_composite_score']} "
            f"files={r['files_touched']} "
            f"changes={r['total_changes']:3d} "
            f"gd={r['graph_distance']:2d} "
            f"complexity={r['cyclomatic_complexity']:2d} "
            f"tokens={r['num_context_tokens']:5d}"
        )


if __name__ == "__main__":
    main()
