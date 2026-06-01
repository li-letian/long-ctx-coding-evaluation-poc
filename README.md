# Long-Context & Complex Reasoning Coding Evaluation — PoC

Proof-of-concept for [GSoC 2026 Issue #23316](https://github.com/google-gemini/gemini-cli/issues/23316): a long-context coding evaluation pipeline for the Gemini CLI, with checked-in sample data limited to source-backed SWE-bench fields.

## Overview

This PoC demonstrates the planned end-to-end architecture for a long-context coding benchmark, plus a checked-in source-backed dataset snapshot:

1. **Schema** — SWE-bench compatible dataset schema with optional long-context extensions
2. **Curation** — GitHub API-driven repository scoring and selection pipeline
3. **Extraction** — PR/issue mining, cross-file dependency analysis, and a three-stage certification scaffold
4. **Evaluation** — Gemini CLI integration with agentic and direct patch modes
5. **Analysis** — Failure taxonomy classifier and visualization code for benchmark reports

## Key Differentiators

- **Agent-centric**: Evaluates the full Gemini CLI agentic loop (read, grep, edit, shell), not just patch generation
- **Multi-language design**: The schema and repository curation cover Python, TypeScript, JavaScript, Go, Rust, Java, C, C++, C#, Dart, Kotlin, Ruby, and Scala, while the current dependency analyzer in the PoC is implemented for Python and TypeScript
- **Difficulty-aware pipeline**: The extraction pipeline defines long-context annotations and certification steps, while the checked-in sample data keeps only source-backed fields
- **SWE-bench compatible**: Dataset instances can be graded directly by the SWE-bench Docker harness
- **Vitest integrated**: Sample `*.eval.ts` adapter for Gemini CLI's behavioral eval framework

## Project Structure

```
long-ctx-coding-evaluation-poc/
├── README.md              # This file
├── pyproject.toml          # Python dependencies
├── proposal.md             # GSoC 2026 proposal
│
├── schema/                 # Dataset schema definitions
│   ├── instance.py         # Pydantic models (30+ fields)
│   └── generate_json_schema.py
│
├── curator/                # Repository curation pipeline
│   ├── github_client.py    # GitHub REST API wrapper
│   ├── repo_scorer.py      # Multi-signal scoring (6 axes)
│   └── repo_registry.py    # 80-repo seed registry, 10+ languages
│
├── extractor/              # Task extraction pipeline
│   ├── pr_miner.py         # Mine complex multi-file PRs
│   ├── dependency_analyzer.py  # Import/call graph analysis (Python + TS)
│   ├── difficulty_certifier.py # 3-stage certification scaffold
│   └── task_builder.py     # Assemble final instances
│
├── pipeline/               # Evaluation pipeline
│   ├── gemini_adapter.py   # Gemini CLI non-interactive adapter
│   ├── agentic_runner.py   # Orchestrate eval runs with trajectory logging
│   ├── swebench_harness.py # SWE-bench Docker harness integration
│   └── reporter.py         # Structured report generation
│
├── analysis/               # Benchmark-report analysis
│   ├── failure_taxonomy.py # 6-category failure classifier
│   └── visualize.py        # matplotlib chart generation
│
├── evals/                  # Gemini CLI Vitest integration
│   └── long-context-benchmark.eval.ts
│
├── docs/
│   └── week1_report.md     # Concise Week 1 mentor update
│
├── data/
│   ├── repos.json          # Seed repository list
│   ├── repos_scored.json   # GitHub-scored repository registry
│   ├── real_instances/     # Local generated SWE-bench snapshot (gitignored)
│   └── sample_results/     # Local generated reports (gitignored)
│
└── scripts/                # CLI entry points
    ├── curate_repos.py     # Score and select repos
    ├── extract_tasks.py    # Extract tasks from a repo
    ├── build_real_dataset.py # Build real dataset from SWE-bench Verified
    ├── run_eval.py         # Run Gemini CLI evaluation
    └── analyze_results.py  # Generate analysis & charts
```

## Quick Start

### Install dependencies

```bash
pip install -e .
```

### Score candidate repositories

```bash
python scripts/curate_repos.py --token $GITHUB_TOKEN --top 40 --output data/repos_scored.json
```

### Extract tasks from a repository

```bash
python scripts/extract_tasks.py pallets/flask --token $GITHUB_TOKEN
```

### Run evaluation

```bash
python scripts/run_eval.py data/real_instances/ --mode agentic --model gemini-2.5-pro
```

### Analyze evaluation results

```bash
python scripts/analyze_results.py path/to/baseline_report.json
```

## Dataset

`data/repos.json` contains the 80-repository candidate pool used for Week 1 curation. `data/repos_scored.json` contains the authenticated GitHub API scoring result for all 80 repositories.

The `data/real_instances/` and `data/sample_results/` directories are local generated artifacts and are gitignored. They can be regenerated from [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) with:

```bash
python scripts/build_real_dataset.py
```

Generated instance JSON files keep only source-backed fields from SWE-bench plus `files_involved`, which is deterministically extracted from each gold patch. Estimated fields such as language, task type, context size, dependency graph, and difficulty score should not be checked in as ground truth.

## Vitest Integration

The eval adapter at `evals/long-context-benchmark.eval.ts` shows how benchmark instances integrate with Gemini CLI's `evalTest` pattern:

```typescript
evalTest('USUALLY_PASSES', {
  name: 'should fix cross-file session bug requiring multi-module understanding',
  files: { /* simulated multi-file workspace */ },
  prompt: 'Fix the session handling bug...',
  assert: async (rig) => {
    // Verify agent read the right files
    // Verify agent edited the correct module
    // Verify the fix handles null sessions
  },
});
```

## Visualization Suite

The PoC includes visualization code for benchmark reports. Use it with an actual evaluation output such as `baseline_report.json`:

```bash
python scripts/analyze_results.py path/to/baseline_report.json
```

### Pipeline Architecture

```mermaid
graph TD
    subgraph "Phase 1: Repo Curation"
        A1[GitHub REST API] --> A2[RepoScorer]
        A2 --> A3[Seed Registry — 80 repos]
    end

    subgraph "Phase 2: Task Extraction"
        B1[PR Miner] --> B2[Dependency Analyzer]
        B2 --> B3[3-Stage Certifier]
        B3 --> B4[TaskBuilder]
    end

    subgraph "Phase 3: Evaluation"
        C1[Agentic Mode]
        C2[Direct Patch Mode]
        C1 --> C3[SWE-bench Harness]
        C2 --> C3
    end

    subgraph "Phase 4: Analysis"
        D1[Failure Taxonomy]
        D2[17 matplotlib Charts]
        D3[Trajectory Analysis]
    end

    A3 --> B1
    B4 --> C1
    B4 --> C2
    C3 --> D1
    C3 --> D2
    C3 --> D3
```

### Difficulty Certification Pipeline

```mermaid
graph LR
    PR[Candidate PR] --> S1[Stage 1: Static AST]
    S1 -->|pass| S2[Stage 2: LLM Probing]
    S1 -->|fail| X1[❌ Filtered]
    S2 -->|certified hard| S3[Stage 3: Env Confirm]
    S2 -->|too easy| X2[❌ Filtered]
    S3 -->|verified| OK[✅ Certified]
    S3 -->|invalid| X3[❌ Filtered]
```

### Checked-In Data Summary

`data/sample_results/real_dataset_report.json`, when generated locally, is a source-backed summary of the SWE-bench subset. It contains dataset provenance, repository counts, file-touch counts, and test-count statistics only. Long-context annotations such as context windows, dependency graphs, and difficulty certificates belong to the extraction pipeline and should not be checked in here as ground truth.

## Architecture Decisions

1. **SWE-bench wire compatibility**: Core fields match `SWEbenchInstance` exactly, enabling direct use of the Docker evaluation harness
2. **Dual eval modes**: Agentic mode tests the full agent loop; direct patch mode enables comparison with non-agentic baselines (LongSWE-Bench style)
3. **Three-stage certification scaffold**: Static analysis, LLM probing, and environment confirmation define the intended long-context certification pipeline, while the checked-in sample data remains source-backed
4. **Trajectory-based failure analysis**: Agent tool-call logs enable structured failure categorization beyond simple pass/fail

## References

- [GSoC Issue #23316](https://github.com/google-gemini/gemini-cli/issues/23316)
- [LongCodeBench (COLM 2025)](https://arxiv.org/abs/2505.07897)
- [SWE-bench (ICLR 2024)](https://www.swebench.com/)
- [SWE-bench Multilingual](https://www.swebench.com/multilingual.html)
- [Gemini CLI Evals](https://github.com/google-gemini/gemini-cli/tree/main/evals)
