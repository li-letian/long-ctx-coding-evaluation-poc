#!/usr/bin/env python3
"""Export the Curated 100 as native Harbor task directories.

Two paths per task:

1. **Native passthrough** — tasks whose source benchmark already ships a real
   Harbor/Terminal-Bench task directory (SWE-gen, Terminal-Bench 2.1, SWE-Marathon,
   LHTB, FrontierSWE, Senior SWE-Bench, beyondSWE, LongCLI-Bench,
   long-horizon-swe-val, RoadmapBench). The original ``tests/`` (real verifier),
   ``environment/`` (real Dockerfile) and ``solution/`` are copied verbatim, and
   AHLHBench difficulty annotations are injected as a ``[metadata.ahlhbench]``
   table in the original ``task.toml``.

2. **SWE-bench-style export** — tasks that carry an embedded ``test_patch`` and
   ``FAIL_TO_PASS`` list. We emit ``tests/test.sh`` that applies the test patch
   and runs the FAIL_TO_PASS tests (targeted for Python; full suite otherwise),
   plus ``environment/Dockerfile`` that clones the repo at the base commit.
   These Dockerfiles are language defaults and are NOT built/verified here.

Usage:
    python3 scripts/export_harbor_native.py \
        --input harbor/curated_100/tasks.jsonl --output harbor/curated_100/tasks \
        [--workspace /path/to/ahlhbench-workspace] [--clean]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import stat
import tomllib
from pathlib import Path

# ---------------------------------------------------------------------------
# Native source locations, relative to --workspace.
# tag -> (base dir, instance_id prefix, style)
# ---------------------------------------------------------------------------
NATIVE_SOURCES: dict[str, tuple[str, str, str]] = {
    "terminal_bench_2_1": ("scratch/bench_sources/terminal-bench-2-1/tasks", "terminal_bench_2_1__", "harbor_full"),
    "swe_marathon": ("scratch/bench_sources/swe-marathon/tasks", "swe_marathon__", "harbor_full"),
    "lhtb": ("scratch/bench_sources/LHTB/tasks", "lhtb__", "harbor_full"),
    "senior_swe_bench": ("scratch/bench_sources/senior-swe-bench/tasks", "senior_swe_bench__", "harbor_full"),
    "frontier_swe": ("scratch/bench_sources/frontier-swe/tasks", "frontier_swe__", "harbor_full"),
    "beyond_swe": ("scratch/bench_sources/beyondswe_harbor/beyondswe", "beyongswe__", "harbor_full"),
    "swe_gen_js": ("scratch/bench_sources/swe-gen-src/SWE-gen-JS/tasks", "swe_gen_js__", "harbor_full"),
    "swe_gen_go": ("scratch/bench_sources/swe-gen-src/SWE-gen-Go/tasks", "swe_gen_go__", "harbor_full"),
    "swe_gen_cpp": ("scratch/bench_sources/swe-gen-src/SWE-gen-Cpp/tasks", "swe_gen_cpp__", "harbor_full"),
    "swe_gen_java": ("scratch/bench_sources/swe-gen-src/SWE-gen-Java/tasks", "swe_gen_java__", "harbor_full"),
    "swe_gen_fn": ("scratch/bench_sources/swe-gen-src/SWE-gen-FN/tasks", "swe_gen_fn__", "harbor_full"),
    "long_horizon_swe_val": ("inhouse-bench/benches/long-horizon-swe-val", "long_horizon_swe_val__", "lhsv"),
    "longcli_bench": ("scratch/bench_sources/longcli-bench/tasks_long_cli", "longcli-bench__", "longcli"),
    "roadmapbench": ("scratch/bench_sources/roadmapbench_meta2", "roadmapbench__", "roadmap"),
}

COPY_IGNORE = shutil.ignore_patterns(".git", "__pycache__", ".DS_Store")

# Oversized binary assets that must not be committed to the git repo.
# instance_id -> (path relative to task dir, replacement note file)
SLIM_ASSETS: dict[str, tuple[str, str]] = {
    # 611MB vendored Dart SDK used only by the oracle solve.sh.
    "frontier_swe__dart-style-haskell": (
        "solution/dart-sdk",
        "solution/README-dart-sdk.md",
    ),
}

BASE_IMAGES = {
    "python": "python:3.11",
    "javascript": "node:20",
    "typescript": "node:20",
    "civet": "node:20",
    "go": "golang:1.22",
    "rust": "rust:1.80",
    "java": "eclipse-temurin:17",
    "kotlin": "eclipse-temurin:17",
    "scala": "eclipse-temurin:17",
    "c": "gcc:13",
    "c++": "gcc:13",
    "ruby": "ruby:3.3",
    "php": "php:8.3-cli",
    "haskell": "haskell:9.6",
    "ocaml": "ocaml/opam:debian-12",
    "reason": "ocaml/opam:debian-12",
    "reasonml": "ocaml/opam:debian-12",
    "elixir": "elixir:1.17",
    "erlang": "erlang:27",
    "clojure": "clojure:temurin-21",
    "dart": "dart:stable",
    "swift": "swift:6.0",
    "shell": "bash:5",
    "zig": "ubuntu:24.04",
    "lua": "ubuntu:24.04",
    "sql": "ubuntu:24.04",
    "c#": "mcr.microsoft.com/dotnet/sdk:8.0",
}
DEFAULT_IMAGE = "ubuntu:24.04"


def toml_str(s: str) -> str:
    """JSON string escaping is valid TOML basic-string escaping for our content."""
    return json.dumps(str(s), ensure_ascii=False)


def toml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    try:
        f = float(str(value))
        return str(f)
    except (TypeError, ValueError):
        return toml_str(value)


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(v) for v in parsed]
        except json.JSONDecodeError:
            pass
        return [value] if value.strip() else []
    return []


def sanitize(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:120]


def short_description(problem: str, limit: int = 200) -> str:
    first = re.split(r"(?<=[.!?。！？])\s", problem.strip().splitlines()[0] if problem.strip() else "")
    text = first[0] if first and first[0] else (problem.strip().splitlines()[0] if problem.strip() else "")
    text = re.sub(r"\s+", " ", text)
    return text[:limit]


def difficulty_tier(score) -> str:
    try:
        s = float(score)
    except (TypeError, ValueError):
        return "unknown"
    return "very_hard" if s >= 12 else "hard" if s >= 8 else "medium"


def ahlhbench_metadata_block(inst: dict) -> str:
    """[metadata.ahlhbench] table injected into a native task.toml."""
    diff = inst.get("difficulty") or {}
    lines = [
        "",
        "[metadata.ahlhbench]",
        f'instance_id = {toml_str(inst["instance_id"])}',
        f'source_benchmark = {toml_str(inst.get("source", ""))}',
        f'repo = {toml_str(inst.get("repo", ""))}',
        f'base_commit = {toml_str(inst.get("base_commit", ""))}',
        f'language = {toml_str(inst.get("language", ""))}',
        f'task_type = {toml_str(inst.get("task_type", ""))}',
        f'context_bracket = {toml_str(inst.get("context_bracket", ""))}',
        f'composite_score = {toml_scalar(diff.get("composite_score", ""))}',
        f'graph_distance = {toml_scalar(diff.get("graph_distance", ""))}',
        f'afferent_coupling = {toml_scalar(diff.get("afferent_coupling", ""))}',
        f'efferent_coupling = {toml_scalar(diff.get("efferent_coupling", ""))}',
        f'change_entropy = {toml_scalar(diff.get("change_entropy", ""))}',
        f'probe_hard = {toml_scalar(bool(diff.get("probe_hard")))}',
    ]
    return "\n".join(lines) + "\n"


def inject_metadata(task_toml: Path, inst: dict) -> None:
    """Append AHLHBench annotations to a native task.toml and re-validate."""
    text = task_toml.read_text(encoding="utf-8")
    if "[metadata.ahlhbench]" not in text:
        text = text.rstrip("\n") + "\n" + ahlhbench_metadata_block(inst)
        task_toml.write_text(text, encoding="utf-8")
    tomllib.loads(task_toml.read_text(encoding="utf-8"))  # raises on invalid TOML


def render_task_toml(inst: dict, agent_timeout: float = 14400.0, verifier_timeout: float = 3600.0) -> str:
    diff = inst.get("difficulty") or {}
    iid = inst["instance_id"]
    lines = [
        'schema_version = "1.1"',
        "",
        "[task]",
        f'name = {toml_str(iid)}',
        f'description = {toml_str(short_description(inst.get("problem_statement", "")))}',
        f'keywords = [{", ".join(toml_str(k) for k in [inst.get("language", ""), inst.get("task_type", ""), inst.get("source", "")] if k)}]',
        "",
        "[metadata]",
        f'source = {toml_str(inst.get("source", ""))}',
        f'repo = {toml_str(inst.get("repo", ""))}',
        f'base_commit = {toml_str(inst.get("base_commit", ""))}',
        f'created_at = {toml_str(inst.get("created_at", ""))}',
        f'language = {toml_str(inst.get("language", ""))}',
        f'task_type = {toml_str(inst.get("task_type", ""))}',
        f'category = {toml_str(inst.get("task_type", ""))}',
        f'difficulty = {toml_str(difficulty_tier(diff.get("composite_score")))}',
        f'context_bracket = {toml_str(inst.get("context_bracket", ""))}',
        f'composite_score = {toml_str(diff.get("composite_score", ""))}',
        f'graph_distance = {toml_str(diff.get("graph_distance", ""))}',
        f'afferent_coupling = {toml_str(diff.get("afferent_coupling", ""))}',
        f'efferent_coupling = {toml_str(diff.get("efferent_coupling", ""))}',
        f'change_entropy = {toml_str(diff.get("change_entropy", ""))}',
        f'probe_hard = {toml_str(diff.get("probe_hard", ""))}',
        "",
        "[verifier]",
        f"timeout_sec = {verifier_timeout}",
        "",
        "[agent]",
        f"timeout_sec = {agent_timeout}",
        "",
        "[environment]",
        "build_timeout_sec = 1800.0",
        "cpus = 2",
        "memory_mb = 8192",
        "storage_mb = 20480",
        "gpus = 0",
        "allow_internet = true",
        "",
    ]
    return "\n".join(lines)


def render_dockerfile(inst: dict) -> str:
    image = BASE_IMAGES.get(str(inst.get("language", "")).lower(), DEFAULT_IMAGE)
    repo = inst.get("repo", "")
    base = inst.get("base_commit", "")
    return f"""# AHLHBench task environment: {inst['instance_id']}
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM {image}

RUN command -v git >/dev/null 2>&1 || \\
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/{repo}.git . && git checkout {base}
"""


def split_gold_patch(patch: str, ftp: list[str]) -> tuple[str, str]:
    """Split a mixed gold patch into (test_patch, solution_patch).

    Some sources (e.g. FEA-Bench feature tasks) ship the new tests inside the
    gold patch itself. Sections whose target file is referenced by FAIL_TO_PASS
    or lives under test/ / tests/ become the test patch; the rest stays gold.
    """
    f2p_files = {t.split("::")[0] for t in ftp if "::" in t}
    sections = re.split(r"(?m)(?=^diff --git )", patch)
    if not any(s.startswith("diff --git ") for s in sections):
        return "", patch
    head = "" if sections[0].startswith("diff --git ") else sections[0]
    test_parts, sol_parts = [], []
    for sec in sections:
        if not sec.startswith("diff --git "):
            continue
        m = re.match(r"diff --git a/\S+ b/(\S+)", sec)
        bpath = m.group(1) if m else ""
        if bpath in f2p_files or bpath.startswith(("test/", "tests/")):
            test_parts.append(sec)
        else:
            sol_parts.append(sec)
    if not test_parts:
        return "", patch
    return head + "".join(test_parts), head + "".join(sol_parts)


def render_test_sh(inst: dict, ftp: list[str], has_patch: bool) -> str:
    """Verifier for SWE-bench-style tasks (embedded test patch)."""
    lang = str(inst.get("language", "")).lower()
    lines = [
        "#!/bin/bash",
        "# Verifier: apply the embedded test patch, then run the FAIL_TO_PASS tests.",
        "set -u",
        "cd /app",
        "",
    ]
    if has_patch:
        lines += [
            "if [ -f /tests/test_patch.patch ]; then",
            "  git apply /tests/test_patch.patch || patch -p1 < /tests/test_patch.patch",
            "fi",
            "",
        ]
    if lang == "python":
        if ftp:
            lines += [
                "mapfile -t F2P < /tests/fail_to_pass.txt",
                'python -m pytest "${F2P[@]}"',
            ]
        else:
            lines.append("python -m pytest")
    elif lang == "go":
        lines.append("go test ./...")
    elif lang == "rust":
        lines.append("cargo test")
    elif lang in ("javascript", "typescript", "civet"):
        lines.append("npm test")
    elif lang in ("java", "kotlin", "scala"):
        lines.append("./mvnw test || mvn test || ./gradlew test || gradle test")
    elif lang in ("c", "c++"):
        lines.append("make test || ctest")
    elif lang == "c#":
        lines.append("dotnet test")
    elif lang == "php":
        lines.append("vendor/bin/phpunit || composer test")
    elif lang == "ruby":
        lines.append("bundle exec rspec || rake test")
    elif lang in ("haskell",):
        lines.append("cabal test || stack test")
    elif lang in ("elixir", "erlang"):
        lines.append("mix test || rebar3 eunit")
    elif lang == "dart":
        lines.append("dart test")
    elif lang == "swift":
        lines.append("swift test")
    elif lang in ("ocaml", "reason", "reasonml"):
        lines.append("dune test || make test")
    elif lang == "clojure":
        lines.append("lein test || clojure -M:test")
    else:
        lines.append("echo 'Wire the repo test suite here.' && exit 1")
    lines.append("")
    return "\n".join(lines)


def render_solve_sh() -> str:
    return """#!/bin/bash
# Oracle solution: apply the gold patch.
set -e
cd /app
git apply /solution/gold.patch || patch -p1 < /solution/gold.patch
"""


def write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


# ---------------------------------------------------------------------------
# Native passthrough styles
# ---------------------------------------------------------------------------

def export_harbor_full(inst: dict, src: Path, task_dir: Path) -> None:
    """Copy a native Harbor task dir verbatim; inject difficulty metadata."""
    shutil.copytree(src, task_dir, ignore=COPY_IGNORE)
    inject_metadata(task_dir / "task.toml", inst)
    slim = SLIM_ASSETS.get(inst["instance_id"])
    if slim:
        rel, note_rel = slim
        heavy = task_dir / rel
        if heavy.exists():
            shutil.rmtree(heavy)
            (task_dir / note_rel).write_text(
                "# Oracle asset not bundled\n\n"
                f"The source benchmark's oracle (`solve.sh`) expects a Dart SDK at `/{rel}`.\n"
                "The 611MB vendored SDK is not committed to this repository; download a\n"
                "Dart SDK (https://dart.dev/get-dart) and place it at that path to run the oracle.\n",
                encoding="utf-8",
            )


def export_lhsv(inst: dict, src: Path, task_dir: Path) -> None:
    """long-horizon-swe-val: real tests/ + instruction.md; generated env/task.toml."""
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    copy_file(src / "instruction.md", task_dir / "instruction.md")
    shutil.copytree(src / "tests", task_dir / "tests", ignore=COPY_IGNORE)
    pr_patch = src / "pr" / "pr.patch"
    if pr_patch.is_file():
        (task_dir / "solution").mkdir(parents=True, exist_ok=True)
        copy_file(pr_patch, task_dir / "solution" / "gold.patch")
        write_executable(task_dir / "solution" / "solve.sh", render_solve_sh())
    (task_dir / "environment" / "Dockerfile").write_text(render_dockerfile(inst), encoding="utf-8")
    (task_dir / "task.toml").write_text(render_task_toml(inst), encoding="utf-8")


def export_longcli(inst: dict, src: Path, task_dir: Path) -> None:
    """LongCLI-Bench (Terminal-Bench layout): task.yaml + INSTRUCTION.md + tests/."""
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    copy_file(src / "INSTRUCTION.md", task_dir / "instruction.md")
    copy_file(src / "INSTRUCTION.md", task_dir / "environment" / "INSTRUCTION.md")  # COPYed by its Dockerfile
    copy_file(src / "Dockerfile", task_dir / "environment" / "Dockerfile")
    # Starter source tree(s) COPYed by the Dockerfile (e.g. cow/, lock/, mmap/).
    for child in sorted(src.iterdir()):
        if child.is_dir() and child.name != "tests":
            shutil.copytree(child, task_dir / "environment" / child.name, ignore=COPY_IGNORE)
    shutil.copytree(src / "tests", task_dir / "tests", ignore=COPY_IGNORE)
    copy_file(src / "run-tests.sh", task_dir / "tests" / "test.sh")
    (task_dir / "tests" / "test.sh").chmod(0o755)
    agent_to = verifier_to = 0.0
    task_yaml = src / "task.yaml"
    if task_yaml.is_file():
        text = task_yaml.read_text(encoding="utf-8", errors="replace")
        m1 = re.search(r"max_agent_timeout_sec:\s*([\d.]+)", text)
        m2 = re.search(r"max_test_timeout_sec:\s*([\d.]+)", text)
        agent_to = float(m1.group(1)) if m1 else 0.0
        verifier_to = float(m2.group(1)) if m2 else 0.0
    (task_dir / "task.toml").write_text(
        render_task_toml(inst, agent_timeout=agent_to or 14400.0,
                         verifier_timeout=verifier_to or 3600.0), encoding="utf-8")
    sol = src / "solution.sh"
    if sol.is_file() and sol.stat().st_size > 0:
        (task_dir / "solution").mkdir(parents=True, exist_ok=True)
        copy_file(sol, task_dir / "solution" / "solve.sh")


def export_roadmap(inst: dict, src: Path, task_dir: Path) -> None:
    """RoadmapBench: instruction + prebuilt image (from task.toml) + changes.patch.

    The source benchmark ships no standalone tests/; verification runs inside
    the prebuilt per-task Docker image referenced by its task.toml.
    """
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    (task_dir / "tests").mkdir(parents=True, exist_ok=True)
    copy_file(src / "instruction.md", task_dir / "instruction.md")
    image = ""
    m = re.search(r'docker_image\s*=\s*"([^"]+)"', (src / "task.toml").read_text(encoding="utf-8"))
    if m:
        image = m.group(1)
    dockerfile = f"# RoadmapBench prebuilt environment for {inst['instance_id']}\nFROM {image or 'ubuntu:24.04'}\n"
    (task_dir / "environment" / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    write_executable(task_dir / "tests" / "test.sh", """#!/bin/bash
# Verification is provided by the RoadmapBench harness inside the prebuilt
# task image (see environment/Dockerfile); no standalone test files are
# shipped by the source benchmark.
echo "Run this task through the RoadmapBench evaluation harness."
""")
    changes = src / "solution" / "changes.patch"
    if changes.is_file():
        (task_dir / "solution").mkdir(parents=True, exist_ok=True)
        copy_file(changes, task_dir / "solution" / "gold.patch")
        write_executable(task_dir / "solution" / "solve.sh", render_solve_sh())
    (task_dir / "task.toml").write_text(render_task_toml(inst), encoding="utf-8")


# ---------------------------------------------------------------------------
# SWE-bench-style export (embedded test patch)
# ---------------------------------------------------------------------------

def export_swebench_style(inst: dict, out_root: Path) -> Path:
    task_dir = out_root / sanitize(inst["instance_id"])
    env_dir = task_dir / "environment"
    tests_dir = task_dir / "tests"
    sol_dir = task_dir / "solution"
    env_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)

    (task_dir / "task.toml").write_text(render_task_toml(inst), encoding="utf-8")
    (task_dir / "instruction.md").write_text(
        (inst.get("problem_statement") or "").strip() + "\n", encoding="utf-8"
    )
    (env_dir / "Dockerfile").write_text(render_dockerfile(inst), encoding="utf-8")

    ftp = as_list(inst.get("FAIL_TO_PASS"))
    test_patch = inst.get("test_patch") or ""
    gold = inst.get("patch") or ""
    has_patch = bool(test_patch.strip())
    if not has_patch and ftp and gold.strip():
        # Feature tasks (e.g. FEA-Bench) embed the new tests in the gold patch.
        derived, gold_only = split_gold_patch(gold, ftp)
        if derived.strip():
            test_patch, gold, has_patch = derived, gold_only, True
    if has_patch:
        (tests_dir / "test_patch.patch").write_text(test_patch, encoding="utf-8")
    if ftp:
        (tests_dir / "fail_to_pass.txt").write_text("\n".join(ftp) + "\n", encoding="utf-8")
    write_executable(tests_dir / "test.sh", render_test_sh(inst, ftp, has_patch))

    if gold.strip():
        sol_dir.mkdir(parents=True, exist_ok=True)
        (sol_dir / "gold.patch").write_text(gold, encoding="utf-8")
        write_executable(sol_dir / "solve.sh", render_solve_sh())

    return task_dir


def resolve_native(inst: dict, workspace: Path):
    """Return (src_dir, style) when the task has a native source dir."""
    tag = inst.get("source", "") or inst.get("source_benchmark", "")
    entry = NATIVE_SOURCES.get(tag)
    if not entry:
        return None
    base_rel, prefix, style = entry
    iid = inst["instance_id"]
    slug = iid[len(prefix):] if iid.startswith(prefix) else iid
    src = workspace / base_rel / slug
    return (src, style) if src.is_dir() else None


def export_task(inst: dict, out_root: Path, workspace: Path) -> str:
    task_dir = out_root / sanitize(inst["instance_id"])
    if task_dir.exists():
        shutil.rmtree(task_dir)

    native = resolve_native(inst, workspace)
    if native:
        src, style = native
        if style == "harbor_full":
            export_harbor_full(inst, src, task_dir)
        elif style == "lhsv":
            export_lhsv(inst, src, task_dir)
        elif style == "longcli":
            export_longcli(inst, src, task_dir)
        elif style == "roadmap":
            export_roadmap(inst, src, task_dir)
        return f"native:{style}"

    export_swebench_style(inst, out_root)
    has_patch = bool((inst.get("test_patch") or "").strip()) or bool(as_list(inst.get("FAIL_TO_PASS")))
    return "swebench:test_patch" if has_patch else "swebench:fallback"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Curated tasks.jsonl")
    ap.add_argument("--output", required=True, help="Output tasks/ directory")
    ap.add_argument("--workspace", default=str(Path(__file__).resolve().parents[2]),
                    help="Workspace root holding scratch/ and inhouse-bench/ source dirs")
    args = ap.parse_args()

    out_root = Path(args.output)
    out_root.mkdir(parents=True, exist_ok=True)
    workspace = Path(args.workspace)

    from collections import Counter
    modes: Counter[str] = Counter()
    n = 0
    missing_native: list[str] = []
    with open(args.input, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            inst = json.loads(line)
            mode = export_task(inst, out_root, workspace)
            if mode == "swebench:fallback" and (inst.get("source", "") or "") in NATIVE_SOURCES:
                missing_native.append(inst["instance_id"])
            modes[mode] += 1
            n += 1

    print(f"exported {n} task dirs to {out_root}")
    for mode, count in modes.most_common():
        print(f"  {mode}: {count}")
    if missing_native:
        print("WARNING: native source dirs not found for:")
        for iid in missing_native:
            print(f"  - {iid}")


if __name__ == "__main__":
    main()
