"""Build a lightweight index of probe candidates.

The opportunistic probe needs to quickly find high-scoring unprobed instances.
Full Pydantic validation of every instance file on every cron run is too slow
because some instance files are very large. This script scans data/ahlhbench_*/
once and writes a small JSON index of the fields the probe needs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_PATH = DATA_DIR / "probe_candidate_index.json"


def _composite_score(raw: dict) -> int:
    cert = raw.get("difficulty_certificate") or {}
    s = cert.get("static_analysis") or {}
    if not s:
        return 0
    score = 0
    gd = s.get("graph_distance", -1)
    if gd >= 3:
        score += 3
    elif gd >= 2:
        score += 2
    entropy = s.get("change_entropy", 0.0)
    if entropy > 1.0:
        score += 2
    elif entropy > 0.5:
        score += 1
    coupling = s.get("afferent_coupling", 0) + s.get("efferent_coupling", 0)
    if coupling >= 10:
        score += 3
    elif coupling >= 3:
        score += 2
    if s.get("files_touched", 0) >= 5:
        score += 1
    tokens = raw.get("num_context_tokens", 0)
    if tokens > 128_000:
        score += 3
    elif tokens > 64_000:
        score += 2
    elif tokens > 32_000:
        score += 1
    return score


def main() -> None:
    entries: list[dict] = []
    skipped = 0
    for subdir in sorted(DATA_DIR.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for p in sorted(subdir.rglob("*.json")):
            if p.name.endswith("_summary.json") or p.name == "summary.json":
                continue
            try:
                raw = json.loads(p.read_text())
            except Exception:
                skipped += 1
                continue
            iid = raw.get("instance_id")
            if not iid:
                skipped += 1
                continue
            test_cmd = raw.get("test_cmd") or ""
            if test_cmd.startswith("harbor_native:"):
                continue
            entries.append({
                "instance_id": iid,
                "path": str(p.relative_to(DATA_DIR.parent)),
                "repo": raw.get("repo", ""),
                "test_cmd": test_cmd,
                "composite_score": _composite_score(raw),
            })

    OUTPUT_PATH.write_text(json.dumps({
        "count": len(entries),
        "skipped": skipped,
        "entries": entries,
    }, indent=2) + "\n")
    print(f"Indexed {len(entries)} probe candidates (skipped {skipped}) -> {OUTPUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
