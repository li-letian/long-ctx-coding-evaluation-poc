"""Select ~1000 probe candidates with prior diversity quotas.

Inputs:
- data/ahlhbench_final/tasks.jsonl (static difficulty + metadata)
- data/llm_probe_results_opportunistic.json (existing probes; uniform-model
  records are reused for free)

Method:
1. Compute an empirical per-source difficulty prior from existing uniform-model
   probe results (hard rate per source).
2. Allocate the target across sources with sqrt-dampened proportional quotas
   (min/max caps), so big sources do not crowd out small/hard ones.
3. Within each source bucket, rank by: already probed by the uniform model
   (free to reuse) > composite score > context tokens. Enforce a per-language
   soft cap across the whole selection for language diversity.

Output:
- data/probe_target_1000.json: {"instance_ids": [...], "by_source": {...}, ...}
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
FINAL_PATH = DATA_DIR / "ahlhbench_final" / "tasks.jsonl"
PROBE_PATH = DATA_DIR / "llm_probe_results_opportunistic.json"
OUT_PATH = DATA_DIR / "probe_target_1000.json"

TARGET = 1000
MIN_COMPOSITE = 4  # quality long tasks only
UNIFORM_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
MIN_PER_SOURCE = 10
MAX_PER_SOURCE = 120
MAX_PER_LANGUAGE = 260


def main() -> None:
    tasks = [json.loads(l) for l in open(FINAL_PATH, encoding="utf-8")]
    probe_records = json.loads(PROBE_PATH.read_text(encoding="utf-8"))

    ultra: dict[str, dict] = {}
    for r in probe_records:
        if r.get("model") == UNIFORM_MODEL:
            ultra[r["instance_id"]] = r

    # Empirical per-source difficulty prior: uniform-model hard rate.
    src_hard: Counter[str] = Counter()
    src_probed: Counter[str] = Counter()
    for t in tasks:
        rec = ultra.get(t["instance_id"])
        if rec is None:
            continue
        src_probed[t["source"]] += 1
        if rec.get("hard"):
            src_hard[t["source"]] += 1
    hard_rate = {
        s: (src_hard[s] / src_probed[s]) if src_probed[s] >= 5 else 0.5
        for s in {t["source"] for t in tasks}
    }

    quality = [t for t in tasks if t["difficulty"].get("composite_score", 0) >= MIN_COMPOSITE]
    by_source: dict[str, list[dict]] = defaultdict(list)
    for t in quality:
        by_source[t["source"]].append(t)

    # sqrt-dampened proportional quota with min/max caps
    weights = {s: math.sqrt(len(ts)) for s, ts in by_source.items()}
    total_w = sum(weights.values())
    quota: dict[str, int] = {}
    for s, w in weights.items():
        q = round(TARGET * w / total_w)
        quota[s] = max(MIN_PER_SOURCE, min(MAX_PER_SOURCE, q, len(by_source[s])))
    # Normalize to TARGET
    while sum(quota.values()) > TARGET:
        s = max(quota, key=lambda k: quota[k] - MIN_PER_SOURCE)
        quota[s] -= 1
    while sum(quota.values()) < TARGET:
        candidates = [s for s in quota if quota[s] < min(MAX_PER_SOURCE, len(by_source[s]))]
        if not candidates:
            break
        s = max(candidates, key=lambda k: hard_rate.get(k, 0.5))
        quota[s] += 1

    def rank_key(t: dict) -> tuple:
        d = t["difficulty"]
        return (
            1 if t["instance_id"] in ultra else 0,  # free reuse first
            d.get("composite_score", 0),
            d.get("graph_distance", 0),
            t.get("num_context_tokens", 0),
        )

    selected: list[dict] = []
    lang_count: Counter[str] = Counter()
    for s in sorted(by_source):
        bucket = sorted(by_source[s], key=rank_key, reverse=True)
        taken = 0
        for t in bucket:
            if taken >= quota[s]:
                break
            lang = t.get("language", "unknown")
            if lang_count[lang] >= MAX_PER_LANGUAGE:
                continue
            selected.append(t)
            lang_count[lang] += 1
            taken += 1

    already = sum(1 for t in selected if t["instance_id"] in ultra)
    need_probe = len(selected) - already
    src_dist = Counter(t["source"] for t in selected)
    lang_dist = Counter(t["language"] for t in selected)
    comp_dist = Counter(t["difficulty"]["composite_score"] for t in selected)

    out = {
        "target": TARGET,
        "selected": len(selected),
        "already_probed_uniform": already,
        "need_new_probes": need_probe,
        "min_composite": MIN_COMPOSITE,
        "uniform_model": UNIFORM_MODEL,
        "source_hard_rate_prior": {s: round(r, 3) for s, r in sorted(hard_rate.items())},
        "by_source": dict(sorted(src_dist.items(), key=lambda x: -x[1])),
        "by_language": dict(sorted(lang_dist.items(), key=lambda x: -x[1])),
        "composite_distribution": dict(sorted(comp_dist.items())),
        "instance_ids": [t["instance_id"] for t in selected],
    }
    OUT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Selected {len(selected)} probe candidates -> {OUT_PATH}")
    print(f"  already probed by uniform model: {already}; need new probes: {need_probe}")
    print(f"  sources: {len(src_dist)}, languages: {len(lang_dist)}")
    print(f"  composite dist: {dict(sorted(comp_dist.items()))}")
    print(f"  top source quotas: {dict(sorted(quota.items(), key=lambda x: -x[1])[:10])}")


if __name__ == "__main__":
    sys.exit(main())
