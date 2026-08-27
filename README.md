# AHLHBench — A Curated Long-Horizon Coding Benchmark

**AHLHBench (Agent Harness Long Horizon Bench)** is a **100-task, difficulty-certified, Harbor-compatible** long-horizon coding benchmark. The tasks are filtered from a pool of 13,616 validated instances drawn from 35 public SWE benchmarks, using a source-backed difficulty filter (dependency-graph depth, coupling, change entropy, and a partial-context LLM probe) to surface tasks that genuinely require broad, cross-file reasoning.

## Source Pool (Pipeline Provenance)

The benchmark was filtered from the following pool:

| Metric | Value |
|---|---|
| Total instances emitted | **13,616** |
| Unique instances after deduplication | **13,616** |
| Quality long tasks (composite ≥ 4) | **8,397** |
| LLM-probed instances | **1,994** |
| Probe-hard instances | **1,595 (~80.0% of probed)** |
| Graph distance resolved | **13,616 / 13,616 (100%)** |
| Sources | 35 |
| Languages | Python, JavaScript, TypeScript, Go, Rust, Java, C, C++, Ruby, PHP, Kotlin, C#, Scala, Haskell, OCaml, ReasonML, Elixir, Erlang, Clojure, Dart, Swift, Shell, Zig, Lua, Civet, SQL (26 total) |

Source breakdown (final Harbor package):

| Source | Total | Quality long tasks | Rate |
|---|---|---|---|
| SWE-gen-JS | 908 | 638 | 70.3% |
| SWE-gen-Cpp | 910 | 647 | 71.1% |
| SWE-gen-Go | 845 | 627 | 74.2% |
| SWE-gen-Java | 693 | 509 | 73.4% |
| SWE-gen-Fn | 714 | 509 | 71.3% |
| SWE-PolyBench | 539 | 220 | 40.8% |
| SWE-bench Multilingual | 296 | 127 | 42.9% |
| SWE-bench Pro | 210 | 140 | 66.7% |
| Multi-SWE-bench v2 | 1,139 | 767 | 67.3% |
| SWE-bench Verified | 500 | 89 | 17.8% |
| SWE-bench-Live | 298 | 183 | 61.4% |
| SWE-bench-Live MultiLang | 270 | 195 | 72.2% |
| long-horizon-swe-val | 198 | 160 | 80.8% |
| DeepSWE | 112 | 110 | 98.2% |
| Kotlin-bench | 100 | 78 | 78.0% |
| SWE-EVO | 48 | 47 | 97.9% |
| SWE-Sharp-Bench | 84 | 45 | 53.6% |
| FeatureBench | 19 | 14 | 73.7% |
| Aider Polyglot | 83 | 0 | 0.0% |
| FrontierSWE | 17 | 17 | 100.0% |
| SWE-Marathon | 20 | 20 | 100.0% |
| LHTB | 46 | 46 | 100.0% |
| TerminalBench 2.1 | 89 | 89 | 100.0% |
| SWE-rebench | 998 | 556 | 55.7% |
| SWE-rebench V2 | 865 | 595 | 68.8% |
| SWE-Next | 996 | 298 | 29.9% |
| MobileDev-Bench | 237 | 154 | 65.0% |
| FEA-Bench | 196 | 163 | 83.2% |
| Senior SWE-Bench | 50 | 50 | 100.0% |
| RoadmapBench | 115 | 115 | 100.0% |
| SWE-CI | 100 | 96 | 96.0% |
| LongCLI-Bench | 21 | 21 | 100.0% |
| OmniCode | 670 | 255 | 38.1% |
| beyond_swe | 500 | 290 | 58.0% |
| SWE-Compass | 730 | 527 | 72.2% |
| **Total** | **13,616** | **8,397** | **61.7%** |

> Note: `build_final_dataset.py` deduplicates by `instance_id` and uses a source-priority list so that canonical sources (e.g., SWE-bench Verified) take precedence over derived aggregations when the same `instance_id` appears in multiple sources.

## The Benchmark

**AHLHBench is the Curated 100** — 100 tasks filtered from the pool above that simultaneously satisfy:

- `probe_hard == True` under a **single uniform probe model** (`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter): 3 partial-context attempts, solved < 50%,
- `composite_score >= 8`,
- `graph_distance >= 2`.

> Methodology note: the dataset-level probe pool was accumulated across several OpenRouter models, and weaker models label almost everything hard (e.g., a 20B model marks 97.5% of its probes hard vs 78.0% for the 550B model). To keep the difficulty certificate consistent, the Curated 100 accepts only probe-hard verdicts from the uniform 550B model. Dataset-level probe statistics remain descriptive and are labeled per model.

Candidate generation (prior-quota probing): `scripts/select_probe_candidates.py` picked **975 probe candidates** from the 8,397 quality long tasks using sqrt-dampened per-source quotas (10-120 each) informed by empirical per-source hard-rate priors, per-language soft caps, and static difficulty ranking; all 975 were then probed with the uniform 550B model (including instruction-only probes for Harbor-native tasks).

Selection strategy (diversity-first): guarantee coverage with one top task per task type, per language, and per source; then fill by descending composite score with caps (source ≤ 8, language ≤ 12, repo ≤ 3, bug-fix share ≤ 55). The result was drawn from an 816-task eligible pool (uniform-model probe-hard) and covers **29 sources, 16 languages, and all 5 task types** (bug fix 55, feature integration 34, architecture change 7, refactoring 3, cross-component debug 1), including 17 tasks from Harbor-native long-horizon benchmarks (RoadmapBench, LHTB, Terminal-Bench 2.1, FrontierSWE, SWE-Marathon, LongCLI-Bench, Senior SWE-Bench); **56% of tasks have ≥ 128K context (100% ≥ 32K)**; 79 of the 100 tasks were solved 0/3 times by the probe model, the remaining 21 only 1/3. Every task ships a runnable verifier: **62 tasks** include their source benchmark's native Harbor `tests/` + `environment/` verbatim (SWE-gen, Terminal-Bench 2.1, SWE-Marathon, LHTB, FrontierSWE, Senior SWE-Bench, beyondSWE, LongCLI-Bench, long-horizon-swe-val, RoadmapBench), and **38** carry an embedded SWE-bench-style `test_patch` with a `FAIL_TO_PASS` list; **97** include an oracle solution.

Artifacts:

- `harbor/curated_100/` — Curated 100 package: 100 native Harbor task dirs under `tasks/` (task.toml + instruction.md + environment/Dockerfile + tests/ + solution/), plus `tasks.jsonl` (SWE-bench fields + difficulty annotations) and `adapter_metadata.json`

This repository ships the benchmark (the Curated 100 package) plus the complete ingestion / analysis / probe pipeline. The full 13,616-instance pool and the full Harbor package are distributed separately.

Additional sources surveyed: **BackendForge**, **FrontierCode**, **MirrorCode**, **SWE-Lancer**, **PRDBench**, **FEA-Bench**, **Rust-SWE-bench**, **SWE-Bench Mobile**, **AutoCodeBench**, **xCodeEval**.

## Pipeline

1. **Ingest** validated tasks from public benchmarks (SWE-bench, DeepSWE, SWE-gen, Multi-SWE-bench, etc.).
2. **Static analysis** builds repo-wide dependency graphs and computes:
   - `graph_distance` — BFS distance from tests to touched files (with filename-based fallback for reconstructed test patches)
   - `afferent_coupling` / `efferent_coupling` — cross-file coupling
   - `change_entropy` — distribution of churn across files
   - `files_touched` — number of non-test files changed
3. **Composite score** ≥ 4 marks a *quality long task*.
4. **LLM probe** uses a strong model via OpenRouter to check whether the task can be solved with partial context; low solve-rate tasks are flagged as *probe-hard*.
5. **Harbor export** produces native Harbor task dirs (`task.toml` + `instruction.md` + `environment/Dockerfile` + `tests/`) plus a SWE-bench-compatible `tasks.jsonl`.

## Repository Layout

```
├── extractor/               # Dependency analyzer + difficulty certifier
├── schema/                  # LongContextInstance schema
├── pipeline/                # SWE-bench harness / agent runner adapters
├── analysis/                # Failure taxonomy + visualization
├── curator/                 # Repository curation (scoring, registry)
├── scripts/                 # Ingestion, reanalysis, probe, and build scripts
├── tests/                   # Unit tests (schema, analyzers, certifier, exporter)
└── harbor/curated_100/      # Curated 100: native Harbor task dirs + tasks.jsonl
```

## Development

```bash
pip install -e ".[dev]"
pytest tests/
```

## Quick Start

```bash
# Rebuild the unified dataset and Harbor package (requires the source data pool)
python3 scripts/build_final_dataset.py

# Inspect the Curated 100 package
python3 - <<'PY'
import json
with open("harbor/curated_100/tasks.jsonl") as f:
    for line in f:
        inst = json.loads(line)
        print(inst["instance_id"], inst.get("language"), inst.get("difficulty", {}).get("composite_score"))
        break
PY
```

## Key Scripts

- `scripts/process_*.py` — Ingest a specific benchmark source.
- `scripts/reanalyze_ahlhbench.py` — Re-run dependency analysis on all existing instances.
- `scripts/recover_graph_distance_v3.py` — Recover unresolved graph distances via filename-based fallback plus structural heuristics (resolved 100% of remaining `-1` instances).
- `scripts/opportunistic_probe.py` — Probe unprobed quality long tasks via OpenRouter models.
- `scripts/build_final_dataset.py` — Merge all sources, attach probe results, export Harbor package.
- `scripts/select_final_curated.py` — Select the Curated 100 showcase subset (probe-hard, composite ≥ 8, graph distance ≥ 2) and export its Harbor package.
- `scripts/export_harbor_native.py` — Export curated tasks as native Harbor task directories (`task.toml` + `instruction.md` + `environment/` + `tests/` + `solution/`). Tasks from Harbor-native sources are re-packaged with their original verifiers; fetch the source task dirs into `data/sources/` (see `NATIVE_SOURCES` in the script) before running.

## Difficulty Certification

AHLHBench uses a **three-stage** difficulty certificate:

1. **Static analysis** (always run) — graph distance, coupling, entropy.
2. **LLM probe** — partial-context solve attempt.
3. **Environment confirmation** (optional) — run the gold patch through the source benchmark's harness.

The core contribution does **not** require Stage 3: because input tasks are already validated by their source benchmarks, the novelty is the explicit, source-backed difficulty filter.

## License

Task content in the bundled packages inherits the licenses of the 35 source benchmarks.
