"""Select the final curated AHLHBench subset (default 100 tasks).

Eligibility:
- probe_hard == True under the uniform probe model (REQUIRED_PROBE_MODEL)
- composite_score >= 8
- graph_distance >= 2

Probe-model uniformity: early opportunistic probes used whichever free model had
quota, mixing strong and weak yardsticks (weak models label almost everything
hard). To keep the difficulty certificate consistent, only tasks whose probe
record comes from REQUIRED_PROBE_MODEL are eligible.

Selection strategy (diversity-first):
1. Take the top task per task_type (guarantees all task types appear).
2. Take the top remaining task per language (guarantees language coverage).
3. Take the top remaining task per source (source diversity).
4. Fill remaining slots by descending composite score, enforcing caps:
   - max 8 per source
   - max 12 per language
   - max 3 per repo
   - bug_fix share capped (soft) to keep non-bug-fix task types visible
5. If caps prevent reaching the target, relax them progressively.

Outputs:
- data/ahlhbench_curated_100/tasks.jsonl
- data/ahlhbench_curated_100/selection_report.json
- harbor/ahlhbench_curated_100/{tasks.jsonl, adapter_metadata.json, README.md}
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FINAL_PATH = DATA_DIR / "ahlhbench_final" / "tasks.jsonl"
PROBE_PATH = DATA_DIR / "llm_probe_results_opportunistic.json"
OUT_DIR = DATA_DIR / "ahlhbench_curated_100"
HARBOR_DIR = Path(__file__).resolve().parent.parent / "harbor" / "ahlhbench_curated_100"
TARGET = 100
MIN_COMPOSITE = 8
MIN_GRAPH_DISTANCE = 2
MAX_PER_SOURCE = 8
MAX_PER_LANGUAGE = 12
MAX_PER_REPO = 3
BUG_FIX_SOFT_CAP = 55  # relaxed only if the fill round cannot reach TARGET
# Strongest free model used for the probe; the only yardstick accepted here.
REQUIRED_PROBE_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


def _load_probe_map() -> dict[str, list[dict]]:
    records = json.loads(PROBE_PATH.read_text(encoding="utf-8"))
    probe_map: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        probe_map[r["instance_id"]].append(r)
    return probe_map


def _ultra_record(t: dict, probe_map: dict[str, list[dict]]) -> dict | None:
    """Return the REQUIRED_PROBE_MODEL probe record for the task, if any."""
    for rec in probe_map.get(t["instance_id"], []):
        if rec.get("model") == REQUIRED_PROBE_MODEL:
            return rec
    return None


def _eligible(t: dict, probe_map: dict[str, list[dict]]) -> bool:
    diff = t.get("difficulty", {})
    if not (
        diff.get("composite_score", 0) >= MIN_COMPOSITE
        and diff.get("graph_distance", -1) >= MIN_GRAPH_DISTANCE
    ):
        return False
    rec = _ultra_record(t, probe_map)
    return rec is not None and rec.get("hard") is True


def _sort_key(t: dict) -> tuple:
    diff = t.get("difficulty", {})
    return (
        diff.get("composite_score", 0),
        diff.get("graph_distance", 0),
        t.get("num_context_tokens", 0),
    )


def main() -> None:
    tasks = [json.loads(line) for line in open(FINAL_PATH, encoding="utf-8")]
    probe_map = _load_probe_map()
    eligible = [t for t in tasks if _eligible(t, probe_map)]
    eligible.sort(key=_sort_key, reverse=True)
    print(f"Eligible pool: {len(eligible)}")

    selected: list[dict] = []
    src_count: Counter[str] = Counter()
    lang_count: Counter[str] = Counter()
    repo_count: Counter[str] = Counter()
    type_count: Counter[str] = Counter()

    def _can_add(t: dict, cap_bug_fix: bool = True) -> bool:
        src = t.get("source", "unknown")
        lang = t.get("language", "unknown")
        repo = t.get("repo", "unknown")
        if not (
            src_count[src] < MAX_PER_SOURCE
            and lang_count[lang] < MAX_PER_LANGUAGE
            and repo_count[repo] < MAX_PER_REPO
        ):
            return False
        if cap_bug_fix and t.get("task_type") == "bug_fix" and type_count["bug_fix"] >= BUG_FIX_SOFT_CAP:
            return False
        return True

    def _add(t: dict) -> None:
        selected.append(t)
        src_count[t.get("source", "unknown")] += 1
        lang_count[t.get("language", "unknown")] += 1
        repo_count[t.get("repo", "unknown")] += 1
        type_count[t.get("task_type", "unknown")] += 1

    def _top_per(key: str) -> None:
        seen: set[str] = set()
        for t in eligible:
            if len(selected) >= TARGET:
                break
            k = t.get(key, "unknown")
            if k in seen:
                continue
            seen.add(k)
            if t in selected:
                continue
            if _can_add(t, cap_bug_fix=False):
                _add(t)

    # 1-3. Guarantee coverage: one top task per task_type, language, source
    _top_per("task_type")
    _top_per("language")
    _top_per("source")

    # 4. Fill by composite, with diversity caps (including bug_fix soft cap)
    for t in eligible:
        if len(selected) >= TARGET:
            break
        if t in selected:
            continue
        if _can_add(t):
            _add(t)

    # 5. Relax caps progressively if still short
    if len(selected) < TARGET:
        for t in eligible:
            if len(selected) >= TARGET:
                break
            if t in selected:
                continue
            if _can_add(t, cap_bug_fix=False):
                _add(t)
    if len(selected) < TARGET:
        for t in eligible:
            if len(selected) >= TARGET:
                break
            if t in selected:
                continue
            _add(t)

    selected = selected[:TARGET]
    print(f"Selected {len(selected)} tasks")

    # Report
    src_dist = Counter(t["source"] for t in selected)
    lang_dist = Counter(t["language"] for t in selected)
    type_dist = Counter(t.get("task_type", "unknown") for t in selected)
    bracket_dist = Counter(t["context_bracket"] for t in selected)
    comp_dist = Counter(t["difficulty"]["composite_score"] for t in selected)
    gd_dist = Counter(t["difficulty"]["graph_distance"] for t in selected)

    report = {
        "target": TARGET,
        "selected": len(selected),
        "eligible_pool": len(eligible),
        "min_composite": MIN_COMPOSITE,
        "min_graph_distance": MIN_GRAPH_DISTANCE,
        "required_probe_model": REQUIRED_PROBE_MODEL,
        "probe_models": dict(Counter(
            _ultra_record(t, probe_map)["model"] for t in selected
        )),
        "field_availability": {
            "with_test_patch": sum(1 for t in selected if t.get("test_patch")),
            "with_patch": sum(1 for t in selected if t.get("patch")),
        },
        "by_source": dict(sorted(src_dist.items(), key=lambda x: -x[1])),
        "by_language": dict(sorted(lang_dist.items(), key=lambda x: -x[1])),
        "by_task_type": dict(sorted(type_dist.items(), key=lambda x: -x[1])),
        "by_context_bracket": dict(sorted(bracket_dist.items())),
        "composite_distribution": dict(sorted(comp_dist.items())),
        "graph_distance_distribution": dict(sorted(gd_dist.items())),
        "selected_ids": [t["instance_id"] for t in selected],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    HARBOR_DIR.mkdir(parents=True, exist_ok=True)

    with (OUT_DIR / "tasks.jsonl").open("w", encoding="utf-8") as f:
        for t in selected:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    with (OUT_DIR / "selection_report.json").open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    with (HARBOR_DIR / "tasks.jsonl").open("w", encoding="utf-8") as f:
        for t in selected:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    metadata = {
        "adapter_name": "ahlhbench_curated_100",
        "version": "1.0.0",
        "total_instances": len(selected),
        "selection_criteria": {
            "probe_hard": True,
            "probe_model": REQUIRED_PROBE_MODEL,
            "composite_score_min": MIN_COMPOSITE,
            "graph_distance_min": MIN_GRAPH_DISTANCE,
        },
        "sources": list(src_dist.keys()),
        "by_source": report["by_source"],
        "by_language": report["by_language"],
        "format": "swebench-jsonl",
        "runner_hint": "Use Harbor's SWE-bench runner or the provided AHLHBench runner.",
    }
    (HARBOR_DIR / "adapter_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    readme = (
        "# AHLHBench Curated 100\n\n"
        "A difficulty-certified long-horizon coding subset selected from AHLHBench.\n\n"
        "## Selection criteria\n\n"
        f"- `probe_hard == True` under a single uniform probe model (`{REQUIRED_PROBE_MODEL}`, 3 partial-context attempts, solved < 50%)\n"
        f"- `composite_score >= {MIN_COMPOSITE}`\n- `graph_distance >= {MIN_GRAPH_DISTANCE}`\n\n"
        "## Contents\n\n"
        "- `tasks.jsonl`: one task per line, SWE-bench core fields + difficulty annotations.\n"
        "- `adapter_metadata.json`: Harbor adapter metadata.\n\n"
        "## Distribution\n\n"
        "### By source\n\n"
        + "\n".join(f"- {src}: {n}" for src, n in report["by_source"].items())
        + "\n\n### By language\n\n"
        + "\n".join(f"- {lang}: {n}" for lang, n in report["by_language"].items())
        + "\n\n### By task type\n\n"
        + "\n".join(f"- {tt}: {n}" for tt, n in report["by_task_type"].items())
        + "\n\n### By context bracket\n\n"
        + "\n".join(f"- {br}: {n}" for br, n in report["by_context_bracket"].items())
        + "\n\n## Field availability\n\n"
        + f"- with `test_patch`: {report['field_availability']['with_test_patch']}/100 — these run directly under a SWE-bench-style harness.\n"
        + f"- with `patch` (gold patch): {report['field_availability']['with_patch']}/100.\n"
        + "- Tasks without an embedded `test_patch` come from sources whose verification material lives in the source benchmark's own harness (e.g., SWE-gen ships Harbor-native `tests/` + `test.sh` task dirs); evaluate those through the source harness.\n"
        + "\n"
    )
    (HARBOR_DIR / "README.md").write_text(readme, encoding="utf-8")

    # Markdown report for docs
    md = [
        "# AHLHBench Curated 100 Selection Report",
        "",
        f"- Target: {TARGET}",
        f"- Selected: {len(selected)}",
        f"- Eligible pool: {len(eligible)}",
        f"- Criteria: probe_hard=True under `{REQUIRED_PROBE_MODEL}`, composite_score>={MIN_COMPOSITE}, graph_distance>={MIN_GRAPH_DISTANCE}",
        "",
        "## By source",
        "",
        "| Source | Count |",
        "|---|---|",
    ]
    md.extend(f"| {src} | {n} |" for src, n in report["by_source"].items())
    md.extend(["", "## By language", "", "| Language | Count |", "|---|---|"])
    md.extend(f"| {lang} | {n} |" for lang, n in report["by_language"].items())
    md.extend(["", "## By task type", "", "| Task type | Count |", "|---|---|"])
    md.extend(f"| {tt} | {n} |" for tt, n in report["by_task_type"].items())
    md.extend(["", "## By context bracket", "", "| Bracket | Count |", "|---|---|"])
    md.extend(f"| {br} | {n} |" for br, n in report["by_context_bracket"].items())
    md.extend(["", "## Field availability", "",
               f"- with `test_patch`: {report['field_availability']['with_test_patch']}/100",
               f"- with `patch` (gold patch): {report['field_availability']['with_patch']}/100",
               "- Tasks without an embedded `test_patch` rely on the source benchmark's own harness (e.g., SWE-gen Harbor-native `tests/` + `test.sh`)."])
    md.extend(["", "## Composite score distribution", "", "| Composite | Count |", "|---|---|"])
    md.extend(f"| {c} | {n} |" for c, n in sorted(comp_dist.items()))
    md.extend(["", "## Graph distance distribution", "", "| Graph distance | Count |", "|---|---|"])
    md.extend(f"| {g} | {n} |" for g, n in sorted(gd_dist.items()))
    (OUT_DIR / "selection_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"Wrote {OUT_DIR / 'tasks.jsonl'}")
    print(f"Wrote {OUT_DIR / 'selection_report.md'}")
    print(f"Wrote {HARBOR_DIR}")


if __name__ == "__main__":
    main()
