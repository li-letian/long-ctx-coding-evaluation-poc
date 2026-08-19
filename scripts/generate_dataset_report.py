"""Generate ahlhbench_dataset_report.md from the current ahlhbench JSON files."""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from schema.instance import LongContextInstance

REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "ahlhbench_dataset_report.md"
AHLHBENCH_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench"
PROBE_PATH = Path(__file__).resolve().parent.parent / "data" / "llm_probe_results.json"


def _load_instances() -> list[LongContextInstance]:
    instances = []
    for path in sorted(AHLHBENCH_DIR.glob("*.json")):
        try:
            instances.append(LongContextInstance.model_validate_json(path.read_text()))
        except Exception:
            continue
    return instances


def _load_probe_results() -> dict[str, dict]:
    if not PROBE_PATH.exists():
        return {}
    try:
        data = json.loads(PROBE_PATH.read_text())
        return {row["instance_id"]: row for row in data}
    except Exception:
        return {}


def _bracket_to_tokens(bracket: str) -> int:
    mapping = {"32K": 32_000, "64K": 64_000, "128K": 128_000, "256K": 256_000, "512K": 512_000, "1M": 1_000_000}
    return mapping.get(bracket, 0)


def _estimated_compactions(tokens: int, window: int = 32_000) -> int:
    """How many times a 32K-context agent would need to compact/reload."""
    if tokens <= window:
        return 1
    return (tokens + window - 1) // window


def _probe_successful(probe: dict | None) -> bool:
    """A probe is successful only if none of its attempts errored out."""
    if not probe:
        return False
    return not any(p.get("error") for p in probe.get("probes", []))


def _composite_score(inst: LongContextInstance, probe: dict | None) -> int:
    """Compute a composite difficulty score from static + context + probe signals."""
    cert = inst.difficulty_certificate
    if not cert:
        return 0
    static = cert.static_analysis
    score = 0

    # Graph distance: 2+ hops is meaningful; 3+ is strong
    if static.graph_distance >= 3:
        score += 3
    elif static.graph_distance >= 2:
        score += 2

    # Change entropy: scattered changes are harder to reason about
    if static.change_entropy > 1.0:
        score += 2
    elif static.change_entropy > 0.5:
        score += 1

    # Coupling: many external dependencies raise regression risk
    coupling = static.afferent_coupling + static.efferent_coupling
    if coupling >= 10:
        score += 3
    elif coupling >= 3:
        score += 2

    # Multi-file scope
    if static.files_touched >= 5:
        score += 1

    # Context size: large contexts force harness compactions
    if inst.num_context_tokens > 128_000:
        score += 3
    elif inst.num_context_tokens > 64_000:
        score += 2
    elif inst.num_context_tokens > 32_000:
        score += 1

    # LLM probe failure is strong evidence of long-context difficulty,
    # but only if the probe itself succeeded (no rate-limit errors).
    if _probe_successful(probe) and probe.get("hard"):
        score += 3

    return score


def _is_hard(inst: LongContextInstance, probe: dict | None) -> bool:
    """判定一个任务是否为优质 long task（composite score >= 4）。"""
    return _composite_score(inst, probe) >= 4


def _metric_table(values: list[float], title: str) -> str:
    if not values:
        return f"**{title}**: no data\n\n"
    return (
        f"**{title}** (n={len(values)}): "
        f"min={min(values):.2f}, max={max(values):.2f}, "
        f"mean={statistics.mean(values):.2f}, median={statistics.median(values):.2f}\n\n"
    )


def main() -> None:
    instances = _load_instances()
    probe_results = _load_probe_results()

    total = len(instances)
    by_language: dict[str, int] = defaultdict(int)
    by_bracket: dict[str, int] = defaultdict(int)
    by_task_type: dict[str, int] = defaultdict(int)

    graph_distances = []
    aff_couplings = []
    eff_couplings = []
    entropies = []
    files_touched = []
    context_tokens = []
    compactions = []
    scores: list[dict] = []

    hard_tasks: list[tuple[str, str]] = []

    for inst in instances:
        by_language[inst.language] += 1
        by_bracket[inst.context_bracket] += 1
        by_task_type[inst.task_type.value] += 1

        cert = inst.difficulty_certificate
        if cert:
            static = cert.static_analysis
            gd = static.graph_distance
            if gd >= 0:
                graph_distances.append(gd)
            aff_couplings.append(static.afferent_coupling)
            eff_couplings.append(static.efferent_coupling)
            entropies.append(static.change_entropy)
            files_touched.append(static.files_touched)

        context_tokens.append(inst.num_context_tokens)
        compactions.append(_estimated_compactions(inst.num_context_tokens))

        scores.append({
            "gd": cert.static_analysis.graph_distance if cert else -1,
            "ca": cert.static_analysis.afferent_coupling if cert else 0,
            "ce": cert.static_analysis.efferent_coupling if cert else 0,
            "entropy": cert.static_analysis.change_entropy if cert else 0,
            "files": cert.static_analysis.files_touched if cert else 0,
            "tokens": inst.num_context_tokens,
        })

        probe = probe_results.get(inst.instance_id)
        score = _composite_score(inst, probe)
        if score >= 4:
            reason = [f"score={score}"]
            if cert:
                s = cert.static_analysis
                if s.graph_distance >= 2:
                    reason.append(f"gd={s.graph_distance}")
                if s.change_entropy > 0.5:
                    reason.append(f"entropy={s.change_entropy:.2f}")
                if (s.afferent_coupling + s.efferent_coupling) >= 3:
                    reason.append(f"Ca+Ce={s.afferent_coupling+s.efferent_coupling}")
            if inst.num_context_tokens > 32_000:
                reason.append(f"{inst.num_context_tokens//1000}K tokens")
            if _probe_successful(probe):
                reason.append(f"probe={probe.get('solved_count',0)}/{probe.get('num_probes',0)}")
            elif probe:
                reason.append("probe-error")
            hard_tasks.append((inst.instance_id, ", ".join(reason) if reason else "composite"))


    lines = [
        "# AHLHBench Dataset Report\n",
        "## 1. Overview\n",
        f"This report summarizes the **ahlhbench** curated task suite of {total} long-context coding tasks. ",
        "Rather than constructing tasks from scratch, ahlhbench starts from validated public coding benchmarks—",
        "primarily the multi-file subset of SWE-bench Verified—and applies a source-backed difficulty filter ",
        "to retain only instances that require genuine cross-file, long-context reasoning. ",
        "Tasks are packaged in a Harbor-compatible format so they can be evaluated directly by Harbor's agent harness.\n\n",
        "**Key design goal**: provide a principled, reproducible way to select long-context tasks from existing ",
        "validated benchmarks, with explicit difficulty annotations rather than simple file/line counts.\n\n",
        "### Source and Format\n",
        "- **Primary source**: multi-file subset of SWE-bench Verified.\n",
        "- **Augmentation**: a small number of custom-mined merged PRs.\n",
        "- **Planned future sources**: SWE-bench Multilingual, Aider Polyglot, and additional custom-mined repositories not covered by SWE-bench.\n",
        "- **Output format**: Harbor-compatible task package (SWE-bench-compatible core fields plus long-context difficulty annotations).\n\n",
        "### Dependency Analysis Improvement\n",
        "After enhancing the dependency analyzer to (1) include test files in the graph, ",
        "(2) resolve Python package imports (`__init__.py`), (3) support `src/` and `lib/` source layouts, ",
        "and (4) resolve JS/TS monorepo package paths under `packages/`, the test-to-patch graph distance ",
        "is now resolved for **56/71 tasks (79%)**, up from only ~10/71 in the previous extraction. ",
        "Unresolved cases are mainly React/Flask tasks with unconventional test-to-implementation linking.\n\n",
        "### Resource Constraints\n",
        "- **No dedicated VM or Docker sandbox** is available for this phase, so Stage 3 ",
        "  (full test-suite environment confirmation) and Harbor-based agent evaluation have not been run.\n",
        "- **No paid API key** is available; the LLM probe uses OpenRouter's limited free tier ",
        "  and is therefore run as a sampling-based signal, not a complete certification.\n",
        "- All static metrics are computed from local repository clones and verified source-backed fields.\n\n",
        "## 2. Dataset Statistics\n",
        f"- **Total instances**: {total}\n",
        "- **By language**:\n",
    ]
    for lang, cnt in sorted(by_language.items(), key=lambda x: -x[1]):
        lines.append(f"  - {lang}: {cnt}\n")
    lines.append("\n- **By context bracket**:\n")
    for bracket in ["32K", "64K", "128K", "256K", "512K", "1M"]:
        if bracket in by_bracket:
            lines.append(f"  - {bracket}: {by_bracket[bracket]}\n")
    lines.append("\n- **By task type**:\n")
    for tt, cnt in sorted(by_task_type.items(), key=lambda x: -x[1]):
        lines.append(f"  - {tt}: {cnt}\n")

    lines.extend([
        "\n## 3. Static Complexity Metrics\n",
        "We compute three source-backed complexity indicators that go beyond simple file/line counts.\n\n",
        "### 3.1 Graph Distance (D)\n",
        "Shortest undirected path from the modified test files to the files changed by the patch. ",
        "A distance of 2+ means the agent must traverse multiple import hops to locate the implementation.\n\n",
        _metric_table(graph_distances, "Graph Distance"),
        f"- Tasks with `graph_distance >= 2`: {sum(1 for v in graph_distances if v >= 2)} / {len(graph_distances)}\n",
        f"- Tasks with `graph_distance >= 3`: {sum(1 for v in graph_distances if v >= 3)} / {len(graph_distances)}\n\n",
        "### 3.2 Afferent / Efferent Coupling (Ca / Ce)\n",
        "Ca = number of external files that depend on the patch files. ",
        "Ce = number of external files the patch files depend on.\n\n",
        _metric_table(aff_couplings, "Afferent Coupling (Ca)"),
        _metric_table(eff_couplings, "Efferent Coupling (Ce)"),
        f"- Tasks with `Ca + Ce >= 3`: {sum(1 for a, e in zip(aff_couplings, eff_couplings) if a + e >= 3)} / {len(aff_couplings)}\n\n",
        "### 3.3 Change Entropy (H)\n",
        "Information-entropy of code churn across files. High entropy means the change is scattered ",
        "rather than localized.\n\n",
        _metric_table(entropies, "Change Entropy"),
        f"- Tasks with `entropy > 0.5`: {sum(1 for v in entropies if v > 0.5)} / {len(entropies)}\n",
        f"- Tasks with `entropy > 1.0`: {sum(1 for v in entropies if v > 1.0)} / {len(entropies)}\n\n",
        "### 3.4 Files Touched\n",
        _metric_table(files_touched, "Files Touched"),
        f"- Multi-file tasks (>= 3 files): {sum(1 for v in files_touched if v >= 3)} / {len(files_touched)}\n\n",
        "## 4. Context Size & Harness Compaction Estimate\n",
        "`num_context_tokens` measures the tokens needed to hold the patch files plus their first-degree ",
        "dependencies. `estimated_compactions` shows how many times a 32K-context agent would need to ",
        "reload/compact context to see all relevant files.\n\n",
        _metric_table(context_tokens, "Context Tokens"),
        _metric_table(compactions, "Estimated Compactions (32K window)"),
        f"- Tasks requiring >128K tokens: {sum(1 for v in context_tokens if v > 128_000)} / {len(context_tokens)}\n",
        f"- Tasks requiring >= 3 compactions: {sum(1 for v in compactions if v >= 3)} / {len(compactions)}\n\n",
    ])

    if probe_results:
        probed = len(probe_results)
        successful = sum(1 for r in probe_results.values() if _probe_successful(r))
        errored = probed - successful
        hard_probe = sum(1 for r in probe_results.values() if _probe_successful(r) and r.get("hard"))
        lines.extend([
            "## 5. Partial-Context LLM Probe\n",
            f"We probed {probed} tasks with a limited free-tier model, providing only the issue plus ",
            "1-2 non-patch context files per attempt. A task is marked `probe-hard` if the model fails ",
            "to identify the correct patch files in the majority of attempts.\n\n",
            f"- Tasks probed: {probed}\n",
            f"- Successful probes (no API error): {successful}\n",
            f"- Probes with API/rate-limit errors: {errored}\n",
            f"- Probe-hard among successful: {hard_probe} ({100*hard_probe/max(successful,1):.1f}%)\n\n",
        ])
    else:
        lines.extend([
            "## 5. Partial-Context LLM Probe\n",
            "LLM probe results are not yet available (requires OpenRouter API key).\n\n",
        ])

    lines.extend([
        "## 6. Quality Long Task List\n",
        "A task is classified as a **quality long task** when its composite difficulty score is **>= 4**. ",
        "The composite score awards points for:\n",
        "- `graph_distance >= 2` (+2) or `>= 3` (+3)\n",
        "- `change_entropy > 0.5` (+1) or `> 1.0` (+2)\n",
        "- `Ca + Ce >= 3` (+2) or `>= 10` (+3)\n",
        "- `files_touched >= 5` (+1)\n",
        "- `num_context_tokens > 32K` (+1), `> 64K` (+2), or `> 128K` (+3)\n",
        "- LLM probe-hard (+3), only counted when the probe attempt succeeded\n\n",
        f"**Total quality long tasks: {len(hard_tasks)}**\n\n",
        "| Instance ID | Reason |\n",
        "|---|---|\n",
    ])

    for inst_id, reason in hard_tasks:
        lines.append(f"| {inst_id} | {reason} |\n")

    lines.extend([
        "\n## 7. Limitations & Next Steps\n",
        "1. **Source diversity**: the current release is sourced primarily from SWE-bench Verified. ",
        "   Future releases will incorporate SWE-bench Multilingual, Aider Polyglot, and custom-mined PRs ",
        "   from repositories not already covered by SWE-bench.\n",
        "2. **Stage 3 environment confirmation** is pending: we have not yet verified that every gold patch ",
        "   passes its `FAIL_TO_PASS` tests in a clean environment, nor have we run agents through Harbor.\n",
        "3. **LLM probe coverage** is limited by free-tier API availability; results should be treated as ",
        "   a directional signal, not a full certification.\n",
        "4. **Language coverage** is still Python-heavy (see Section 2); future work should add more ",
        "   Go, Java, Rust, and C++ tasks.\n",
        "5. **Dependency analyzer** does not yet resolve dynamic imports, re-exports, or framework-specific ",
        "   aliases (e.g., webpack path aliases); graph_distance may be conservative.\n",
    ])

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("".join(lines))
    print(f"Wrote report to {REPORT_PATH}")
    print(f"Quality long tasks identified: {len(hard_tasks)}")

    successful_probes = sum(1 for r in probe_results.values() if _probe_successful(r))
    summary = {
        "dataset_name": "ahlhbench",
        "total_instances": total,
        "quality_long_tasks": len(hard_tasks),
        "graph_distance_resolved": sum(1 for s in scores if s["gd"] >= 0),
        "graph_distance_unresolved": sum(1 for s in scores if s["gd"] == -1),
        "llm_probe_total": len(probe_results),
        "llm_probe_successful": successful_probes,
        "llm_probe_errors": len(probe_results) - successful_probes,
        "llm_probe_hard": sum(1 for r in probe_results.values() if _probe_successful(r) and r.get("hard")),
        "by_language": dict(by_language),
        "by_task_type": dict(by_task_type),
        "by_context_bracket": dict(by_bracket),
    }
    summary_path = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Updated summary: {summary_path}")


if __name__ == "__main__":
    main()
