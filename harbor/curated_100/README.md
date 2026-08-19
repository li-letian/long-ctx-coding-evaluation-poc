# AHLHBench Curated 100

A difficulty-certified long-horizon coding subset selected from AHLHBench.

## Selection criteria

- `probe_hard == True` under a single uniform probe model (`nvidia/nemotron-3-ultra-550b-a55b:free`, 3 partial-context attempts, solved < 50%)
- `composite_score >= 8`
- `graph_distance >= 2`

## Contents

- `tasks/` — the 100 tasks in Harbor layout (one directory per task). Each task dir contains `task.toml`, `instruction.md`, `environment/`, `tests/`, and (for 97 tasks) `solution/`. Tasks from Harbor-native sources keep their original task definition with the AHLHBench difficulty certificate injected under `[metadata.ahlhbench]`; SWE-bench-style tasks carry a generated schema-1.1 `task.toml`, an embedded `test_patch.patch` + `fail_to_pass.txt`, and a `test.sh` that applies the patch and runs the FAIL_TO_PASS tests.
- `tasks.jsonl` — the same 100 tasks in SWE-bench JSONL form (core fields + difficulty annotations), consumable via Harbor's SWE-bench runner.
- `adapter_metadata.json` — adapter metadata.

## Distribution

### By source

- swe_gen_js: 8
- swe_compass: 8
- swe_gen_java: 8
- swe_gen_fn: 8
- beyond_swe: 7
- swe_gen_go: 7
- kotlin_bench: 6
- swe_gen_cpp: 5
- swe_rebench_v2: 4
- swe_bench_live_multilang: 4
- mobiledev_bench: 4
- frontier_swe: 3
- longcli_bench: 3
- roadmapbench: 3
- swe_marathon: 3
- polybench: 3
- lhtb: 2
- long_horizon_swe_val: 2
- senior_swe_bench: 2
- swe_sharp_bench: 1
- multi_swe_bench_v2: 1
- swe_bench_live: 1
- deep_swe: 1
- terminal_bench_2_1: 1
- omni_code: 1
- swe_rebench: 1
- multilingual: 1
- fea_bench: 1
- pro: 1

### By language

- rust: 12
- kotlin: 12
- python: 12
- go: 12
- c: 12
- typescript: 8
- java: 8
- javascript: 6
- c++: 5
- haskell: 4
- ocaml: 3
- reason: 2
- c#: 1
- php: 1
- elixir: 1
- clojure: 1

### By task type

- bug_fix: 55
- feature_integration: 34
- architecture_change: 7
- refactoring: 3
- cross_component_debug: 1

### By context bracket

- 128K: 32
- 1M: 2
- 256K: 13
- 32K: 25
- 512K: 9
- 64K: 19

## Field availability

- Every task ships a runnable verifier under `tests/`: **62/100** carry the source benchmark's native Harbor `tests/` + `environment/` verbatim (SWE-gen, Terminal-Bench 2.1, SWE-Marathon, LHTB, FrontierSWE, Senior SWE-Bench, beyondSWE, LongCLI-Bench, long-horizon-swe-val, RoadmapBench); **38/100** carry an embedded SWE-bench-style `test_patch` + `fail_to_pass.txt`.
- **97/100** include an oracle solution under `solution/`.
- For the 38 SWE-bench-style tasks, `environment/Dockerfile` is a language-appropriate default (clone repo at base commit) that has not been built; tune per-repo dependencies before running. Native tasks keep their source benchmark's own Dockerfiles.

