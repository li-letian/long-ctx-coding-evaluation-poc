"""Build the final unified AHLHBench dataset and Harbor export.

This script:
1. Loads every LongContextInstance under data/ahlhbench_*/
2. Merges opportunistic LLM probe results
3. Recomputes composite difficulty scores consistently
4. Writes a unified tasks.jsonl plus per-source summaries
5. Exports a Harbor-compatible package under harbor/ahlhbench/
"""

from __future__ import annotations

import atexit
import fcntl
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import (
    LongContextInstance,
    DynamicProbeResult,
    DifficultyCertificate,
    StaticAnalysisResult,
    DependencyGraph,
    DependencyEdge,
    TaskType,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_DIR = DATA_DIR / "ahlhbench_final"
HARBOR_DIR = Path(__file__).resolve().parent.parent / "harbor" / "ahlhbench"


def _acquire_build_lock() -> bool:
    """Acquire a PID file lock so concurrent cron/watcher runs do not clobber output."""
    lock_path = Path("/tmp/ahlhbench_build_final_dataset.lock")
    lock_file = open(lock_path, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        return False
    lock_file.write(str(os.getpid()) + "\n")
    lock_file.flush()
    atexit.register(lambda: (fcntl.flock(lock_file, fcntl.LOCK_UN), lock_file.close()))
    return True


if not _acquire_build_lock():
    print("Another build_final_dataset.py is already running; exiting.", flush=True)
    sys.exit(0)


def _fast_construct_instance(raw: dict) -> LongContextInstance:
    """Build a LongContextInstance from a raw dict without full Pydantic validation.

    This is significantly faster than model_validate_json for large files because
    it skips per-field validation. Nested models are constructed shallowly so
    attribute access still works for the fields used by composite_score and the
    Harbor exporter.
    """
    cert_raw = raw.get("difficulty_certificate")
    if isinstance(cert_raw, dict):
        sa_raw = cert_raw.get("static_analysis")
        if isinstance(sa_raw, dict):
            cert_raw["static_analysis"] = StaticAnalysisResult.model_construct(**sa_raw)
        dp_raw = cert_raw.get("dynamic_probe")
        if isinstance(dp_raw, dict):
            cert_raw["dynamic_probe"] = DynamicProbeResult.model_construct(**dp_raw)
        raw["difficulty_certificate"] = DifficultyCertificate.model_construct(**cert_raw)

    tt_raw = raw.get("task_type")
    if isinstance(tt_raw, str):
        try:
            raw["task_type"] = TaskType(tt_raw)
        except ValueError:
            pass

    dg_raw = raw.get("dependency_graph")
    if isinstance(dg_raw, dict):
        edges_raw = dg_raw.get("edges")
        if isinstance(edges_raw, list):
            dg_raw["edges"] = [DependencyEdge.model_construct(**e) for e in edges_raw]
        raw["dependency_graph"] = DependencyGraph.model_construct(**dg_raw)

    return LongContextInstance.model_construct(**raw)


def composite_score(inst: LongContextInstance) -> int:
    """Consistent integer composite score used across all source adapters."""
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


def load_probe_results(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        results = json.loads(path.read_text())
        return {r["instance_id"]: r for r in results}
    except Exception as e:
        print(f"Warning: could not load probe results from {path}: {e}", file=sys.stderr)
        return {}


def merge_probe_into_instance(inst: LongContextInstance, probe: dict | None) -> LongContextInstance:
    """Attach opportunistic probe result to the instance's difficulty certificate."""
    if probe is None:
        return inst
    cert = inst.difficulty_certificate
    if cert is None:
        return inst

    probes = probe.get("probes", [])
    solved_count = sum(1 for p in probes if p.get("solved"))
    num_probes = probe.get("num_probes", len(probes) or 3)
    certified_hard = solved_count < (num_probes / 2)

    contexts_used = []
    for p in probes:
        ctx = p.get("context", p.get("context_files", []))
        if not ctx and "files_used" in p:
            ctx = p["files_used"]
        contexts_used.append(ctx)

    cert.dynamic_probe = DynamicProbeResult(
        num_probes=num_probes,
        partial_context_solves=solved_count,
        contexts_used=contexts_used,
        certified_hard=certified_hard,
    )

    # Recompute overall_score using the certifier's weighting
    static = cert.static_analysis
    static_score = 0.0
    if static.cross_module_changes:
        static_score += 0.10
    static_score += min(0.10, static.coupling_score * 0.10)
    static_score += min(0.05, static.files_touched * 0.01)
    if static.graph_distance >= 3:
        static_score += 0.05
    elif static.graph_distance == 2:
        static_score += 0.03
    static_score += min(0.05, static.change_entropy * 0.03)
    static_score += min(0.05, static.efferent_coupling * 0.005)
    static_score = min(0.40, static_score)

    dynamic_score = 0.0
    if certified_hard:
        dynamic_score = 0.40
    else:
        fail_rate = 1 - (solved_count / max(num_probes, 1))
        dynamic_score = fail_rate * 0.30

    env_score = 0.20 if cert.environment_confirmed else 0.0
    cert.overall_score = min(1.0, static_score + dynamic_score + env_score)

    # Avoid expensive full Pydantic re-validation; the fast-constructed instance
    # already has the correct shape and the probe fields are set above.
    return inst


def source_from_path(path: Path) -> str:
    """Derive source from parent directory name (e.g., data/ahlhbench_deep_swe)."""
    return path.parent.name.replace("ahlhbench_", "")


def normalize_language(lang: str) -> str:
    mapping = {
        "js": "javascript",
        "ts": "typescript",
        "jsx": "javascript",
        "tsx": "typescript",
        "py": "python",
        "rb": "ruby",
        "rs": "rust",
        "cpp": "c++",
        "c++": "c++",
        "c": "c",
        "cs": "c#",
        "csharp": "c#",
        "kt": "kotlin",
        "swift": "swift",
        "go": "go",
        "java": "java",
    }
    return mapping.get(lang.lower(), lang.lower())


# When the same instance_id appears in multiple source directories, prefer the
# canonical / primary source so that final reporting reflects the highest-fidelity
# origin. Derived or aggregated sources (e.g., multi-swe-bench, omni-code) are
# deprioritized even if they are processed later alphabetically.
SOURCE_PRIORITY = [
    "swebench_verified",
    "terminal_bench_2_1",
    "deep_swe",
    "swe_marathon",
    "frontier_swe",
    "beyond_swe",
    "swe_ci",
    "longcli_bench",
    "swe_bench_live",
    "swe_bench_live_multilang",
    "pro",
    "multilingual",
    "long_horizon_swe_val",
    "lhtb",
    "swe_evo",
    "swe_next",
    "swe_rebench",
    "swe_rebench_v2",
    "swe_sharp_bench",
    "multi_swe_bench",
    "multi_swe_bench_v2",
    "omni_code",
    "swe_compass",
]


def _source_sort_key(subdir: Path) -> tuple[int, str]:
    src = subdir.name.replace("ahlhbench_", "")
    try:
        prio = SOURCE_PRIORITY.index(src)
    except ValueError:
        prio = len(SOURCE_PRIORITY)
    return (prio, subdir.name)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    HARBOR_DIR.mkdir(parents=True, exist_ok=True)

    probe_results = load_probe_results(DATA_DIR / "llm_probe_results_opportunistic.json")
    print(f"Loaded {len(probe_results)} opportunistic probe results")

    instances: list[LongContextInstance] = []
    failures: list[str] = []
    seen_ids: set[str] = set()
    source_by_id: dict[str, str] = {}

    # Output/derived directories that must never be re-ingested as sources.
    SKIP_DIRS = {OUTPUT_DIR.name, "ahlhbench_curated_100"}

    for subdir in sorted(DATA_DIR.glob("ahlhbench_*"), key=_source_sort_key):
        if not subdir.is_dir() or subdir.name in SKIP_DIRS:
            continue
        for path in sorted(subdir.rglob("*.json")):
            if path.name.endswith("_summary.json") or path.name == "summary.json":
                continue
            try:
                inst = _fast_construct_instance(json.loads(path.read_text()))
            except Exception as e:
                failures.append(f"{path}: {e}")
                continue
            if inst.instance_id in seen_ids:
                failures.append(f"{path}: duplicate instance_id {inst.instance_id}")
                continue
            seen_ids.add(inst.instance_id)
            inst = merge_probe_into_instance(inst, probe_results.get(inst.instance_id))
            # Normalize language casing for consistent reporting
            inst.language = normalize_language(inst.language)
            inst.languages = [normalize_language(l) for l in inst.languages]
            source_by_id[inst.instance_id] = source_from_path(path)
            instances.append(inst)

    print(f"Loaded {len(instances)} instances ({len(failures)} load failures)")

    # Source-level and overall summaries
    by_source: dict[str, list[LongContextInstance]] = defaultdict(list)
    for inst in instances:
        src = source_by_id.get(inst.instance_id, "unknown")
        by_source[src].append(inst)

    quality_instances = [inst for inst in instances if composite_score(inst) >= 4]
    probed_instances = [inst for inst in instances if inst.difficulty_certificate and inst.difficulty_certificate.dynamic_probe]
    hard_probed = [inst for inst in probed_instances if inst.difficulty_certificate.dynamic_probe.certified_hard]

    summary = {
        "dataset_name": "ahlhbench_final",
        "total_instances": len(instances),
        "quality_long_tasks": len(quality_instances),
        "probed_instances": len(probed_instances),
        "probe_hard": len(hard_probed),
        "by_source": {},
        "by_language": {},
        "by_context_bracket": {},
        "by_task_type": {},
    }

    for src, src_insts in sorted(by_source.items()):
        src_quality = [i for i in src_insts if composite_score(i) >= 4]
        src_probed = [i for i in src_insts if i.difficulty_certificate and i.difficulty_certificate.dynamic_probe]
        src_hard = [i for i in src_probed if i.difficulty_certificate.dynamic_probe.certified_hard]
        summary["by_source"][src] = {
            "total": len(src_insts),
            "quality_long_tasks": len(src_quality),
            "probed": len(src_probed),
            "probe_hard": len(src_hard),
        }

    for inst in instances:
        summary["by_language"][inst.language] = summary["by_language"].get(inst.language, 0) + 1
        summary["by_context_bracket"][inst.context_bracket] = summary["by_context_bracket"].get(inst.context_bracket, 0) + 1
        summary["by_task_type"][inst.task_type.value] = summary["by_task_type"].get(inst.task_type.value, 0) + 1

    summary_path = OUTPUT_DIR / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Summary written to {summary_path}")
    print(json.dumps(summary, indent=2))

    # Write unified tasks.jsonl (all instances)
    tasks_path = OUTPUT_DIR / "tasks.jsonl"
    with tasks_path.open("w", encoding="utf-8") as f:
        for inst in instances:
            record = inst.to_swebench_dict()
            record["language"] = inst.language
            record["languages"] = inst.languages
            record["context_bracket"] = inst.context_bracket
            record["num_context_tokens"] = inst.num_context_tokens
            record["task_type"] = inst.task_type.value
            record["files_involved"] = inst.files_involved
            record["context_files"] = inst.context_files
            record["difficulty"] = {
                "composite_score": composite_score(inst),
                "overall_score": inst.difficulty_certificate.overall_score if inst.difficulty_certificate else 0.0,
                "graph_distance": inst.difficulty_certificate.static_analysis.graph_distance if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else -1,
                "afferent_coupling": inst.difficulty_certificate.static_analysis.afferent_coupling if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0,
                "efferent_coupling": inst.difficulty_certificate.static_analysis.efferent_coupling if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0,
                "change_entropy": inst.difficulty_certificate.static_analysis.change_entropy if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0.0,
                "files_touched": inst.difficulty_certificate.static_analysis.files_touched if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0,
                "probe_hard": inst.difficulty_certificate.dynamic_probe.certified_hard if inst.difficulty_certificate and inst.difficulty_certificate.dynamic_probe else False,
                "environment_confirmed": inst.difficulty_certificate.environment_confirmed if inst.difficulty_certificate else False,
            }
            record["source"] = source_by_id.get(inst.instance_id, "unknown")
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Unified tasks written to {tasks_path}")

    # Harbor-compatible export (quality subset for now; can be all)
    harbor_records: list[dict] = []
    for inst in instances:
        record = inst.to_swebench_dict()
        record["language"] = inst.language
        record["context_bracket"] = inst.context_bracket
        record["num_context_tokens"] = inst.num_context_tokens
        record["difficulty"] = {
            "composite_score": composite_score(inst),
            "overall_score": inst.difficulty_certificate.overall_score if inst.difficulty_certificate else 0.0,
            "graph_distance": inst.difficulty_certificate.static_analysis.graph_distance if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else -1,
            "afferent_coupling": inst.difficulty_certificate.static_analysis.afferent_coupling if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0,
            "efferent_coupling": inst.difficulty_certificate.static_analysis.efferent_coupling if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0,
            "change_entropy": inst.difficulty_certificate.static_analysis.change_entropy if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis else 0.0,
            "composite_score_threshold": 4,
            "probe_hard": inst.difficulty_certificate.dynamic_probe.certified_hard if inst.difficulty_certificate and inst.difficulty_certificate.dynamic_probe else False,
            "environment_confirmed": inst.difficulty_certificate.environment_confirmed if inst.difficulty_certificate else False,
        }
        record["source"] = source_by_id.get(inst.instance_id, "unknown")
        harbor_records.append(record)

    harbor_tasks_path = HARBOR_DIR / "tasks.jsonl"
    with harbor_tasks_path.open("w", encoding="utf-8") as f:
        for rec in harbor_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    metadata = {
        "adapter_name": "ahlhbench",
        "version": "0.2.0",
        "total_instances": len(harbor_records),
        "quality_long_tasks": len(quality_instances),
        "composite_score_threshold": 4,
        "sources": list(summary["by_source"].keys()),
        "by_source": summary["by_source"],
        "by_language": summary["by_language"],
        "format": "swebench-jsonl",
        "runner_hint": "Use Harbor's SWE-bench runner or the provided AHLHBench runner.",
    }
    (HARBOR_DIR / "adapter_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    readme = (
        "# AHLHBench Harbor Package\n\n"
        "A curated, difficulty-certified long-context coding task suite in Harbor-compatible format.\n\n"
        "## Contents\n\n"
        "- `tasks.jsonl`: one task per line. Each record contains SWE-bench core fields plus long-context difficulty annotations.\n"
        "- `adapter_metadata.json`: Harbor adapter metadata.\n\n"
        "## Sources\n\n"
        f"This release aggregates {len(harbor_records)} instances from the following sources:\n\n"
        + "\n".join(f"- **{src}**: {info['total']} instances, {info['quality_long_tasks']} quality long tasks" for src, info in sorted(summary["by_source"].items()))
        + f"\n\n**Quality long tasks (composite score >= 4): {len(quality_instances)}**\n\n"
        "## Usage\n\n"
        "Load `tasks.jsonl` with Harbor's SWE-bench runner or run:\n\n"
        "```bash\n"
        "harbor run --path ./harbor/ahlhbench --agent <agent> --model <model>\n"
        "```\n\n"
        "## Difficulty annotations\n\n"
        "Each task includes `difficulty.composite_score`, `difficulty.overall_score`, "
        "`difficulty.graph_distance`, `difficulty.afferent_coupling`, `difficulty.efferent_coupling`, "
        "`difficulty.change_entropy`, and `difficulty.probe_hard`. "
        "Tasks with `composite_score >= 4` are considered quality long tasks.\n"
    )
    (HARBOR_DIR / "README.md").write_text(readme, encoding="utf-8")

    print(f"Harbor package exported to {HARBOR_DIR}")
    print(f"  Total tasks: {len(harbor_records)}")
    print(f"  Quality long tasks: {len(quality_instances)}")

    # Refresh the lightweight probe candidate index so the opportunistic probe
    # can start quickly on the next cron cycle without re-reading all instances.
    try:
        import subprocess
        subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "build_probe_index.py")],
            check=True, timeout=1200,
        )
        print("Probe candidate index refreshed")
    except Exception as e:
        print(f"Warning: could not refresh probe index: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
