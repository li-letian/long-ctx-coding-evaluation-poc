"""Process Aider Polyglot with AHLHBench's difficulty pipeline.

Aider Polyglot is derived from Exercism exercises. Each exercise lives in its
own directory and contains:

* ``.docs/instructions.md`` — problem statement
* a stub file to edit (e.g. ``pov.py``, ``house.js``)
* ``.meta/example.*`` or ``.meta/proof.ci.js`` — reference implementation
* a test file (e.g. ``pov_test.py``, ``house.spec.js``)

We treat the diff from stub → reference implementation as the gold patch and
run the static difficulty certifier on the exercise directory. Because Exercism
exercises are usually small (1–3 files), most instances will score low; the
script is mainly used to confirm that the pipeline can ingest non-SWE-bench
sources and to surface any unexpectedly multi-file exercises.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor.dependency_analyzer import DependencyAnalyzer
from extractor.difficulty_certifier import DifficultyCertifier
from extractor.pr_miner import PullRequestCandidate
from extractor.task_builder import TaskBuilder
from schema.instance import LongContextInstance

POLYGLOT_ROOT = Path(os.environ.get(
    "POLYGLOT_ROOT",
    Path(__file__).resolve().parents[1] / "data" / "sources" / "polyglot-benchmark",
))
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_polyglot"
SUPPORTED_LANGS = {
    "python": {"ext": ".py", "test_suffixes": ["_test.py"], "example_names": ["example.py"]},
    "javascript": {"ext": ".js", "test_suffixes": [".spec.js", ".test.js"], "example_names": ["proof.ci.js", "example.js"]},
}


def _find_file(exercise_dir: Path, candidates: list[str]) -> Path | None:
    for name in candidates:
        path = exercise_dir / name
        if path.is_file():
            return path
        path = exercise_dir / ".meta" / name
        if path.is_file():
            return path
    return None


def _find_stub(exercise_dir: Path, ext: str) -> Path | None:
    for path in exercise_dir.iterdir():
        if path.is_file() and path.suffix == ext and not path.name.startswith("."):
            return path
    return None


def _find_test(exercise_dir: Path, test_suffixes: list[str]) -> Path | None:
    for suffix in test_suffixes:
        for path in exercise_dir.iterdir():
            if path.is_file() and path.name.endswith(suffix):
                return path
    return None


def _make_diff(stub_path: Path, example_path: Path) -> str:
    """Generate a unified diff from stub to reference implementation."""
    try:
        result = subprocess.run(
            ["diff", "-u", str(stub_path), str(example_path)],
            capture_output=True, text=True, timeout=30,
        )
        # diff returns 1 when files differ, which is expected
        raw = result.stdout
    except Exception as e:
        return f"--- a/{stub_path.name}\n+++ b/{stub_path.name}\n@@ error: {e} @@\n"

    if not raw:
        return ""

    # Rewrite headers to look like a git diff with relative paths
    lines = raw.splitlines()
    out: list[str] = []
    for line in lines:
        if line.startswith("--- "):
            out.append(f"--- a/{stub_path.name}")
        elif line.startswith("+++ "):
            out.append(f"+++ b/{stub_path.name}")
        else:
            out.append(line)
    return "\n".join(out)


def _patch_stats_per_file(patch: str) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}
    current_file: str | None = None
    for line in patch.splitlines():
        m = re.match(r"^diff --git a/(.*?) b/\1", line)
        if m:
            current_file = m.group(1)
            stats.setdefault(current_file, {"additions": 0, "deletions": 0, "changes": 0})
            continue
        if current_file is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            stats[current_file]["additions"] += 1
            stats[current_file]["changes"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            stats[current_file]["deletions"] += 1
            stats[current_file]["changes"] += 1
    return stats


def composite_score(static: dict) -> int:
    s = 0
    gd = static.get("graph_distance", -1)
    if gd >= 3:
        s += 3
    elif gd >= 2:
        s += 2
    entropy = static.get("change_entropy", 0.0)
    if entropy > 1.0:
        s += 2
    elif entropy > 0.5:
        s += 1
    c = static.get("afferent_coupling", 0) + static.get("efferent_coupling", 0)
    if c >= 10:
        s += 3
    elif c >= 3:
        s += 2
    if static.get("files_touched", 0) >= 5:
        s += 1
    tokens = static.get("num_context_tokens", 0)
    if tokens > 128_000:
        s += 3
    elif tokens > 64_000:
        s += 2
    elif tokens > 32_000:
        s += 1
    return s


def _build_one(
    lang: str,
    exercise_name: str,
    exercise_dir: Path,
    stub_path: Path,
    example_path: Path,
    test_path: Path | None,
    instructions: str,
    dep_graph,
    certifier: DifficultyCertifier,
    builder: TaskBuilder,
) -> LongContextInstance | None:
    instance_id = f"aider-polyglot__{lang}__{exercise_name}"
    repo = f"aider-polyglot/{lang}_{exercise_name}"
    patch = _make_diff(stub_path, example_path)
    test_patch = ""

    files = [stub_path.name]
    patch_stats = _patch_stats_per_file(patch)

    file_contents: dict[str, str] = {}
    for path in exercise_dir.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".js", ".ts", ".jsx", ".tsx"}:
            rel = str(path.relative_to(exercise_dir))
            try:
                file_contents[rel] = path.read_text(errors="replace")
            except Exception:
                file_contents[rel] = ""

    def _file_entry(filename: str) -> dict:
        s = patch_stats.get(filename, {"additions": 0, "deletions": 0, "changes": 0})
        return {"filename": filename, **s}

    test_files = [test_path.name] if test_path else []
    unique_files = [stub_path.name] + [f for f in test_files if f != stub_path.name]

    cand = PullRequestCandidate(
        repo=repo,
        pr_number=0,
        issue_number=None,
        title=exercise_name,
        body=instructions,
        merged_at="",
        base_sha="",
        merge_sha="",
        changed_files=len(unique_files),
        additions=sum(s["additions"] for s in patch_stats.values()),
        deletions=sum(s["deletions"] for s in patch_stats.values()),
        files=[_file_entry(f) for f in unique_files],
    )

    certificate = certifier.certify(cand, dep_graph, file_contents)
    instance = builder.build(
        cand, dep_graph, certificate,
        file_contents=file_contents,
        gold_diff=patch,
        test_diff=test_patch,
        test_cmd="",
        repo_root=exercise_dir,
    )

    inst_dict = instance.model_dump()
    inst_dict["instance_id"] = instance_id
    inst_dict["repo"] = repo
    inst_dict["base_commit"] = ""
    inst_dict["test_patch"] = test_patch
    inst_dict["FAIL_TO_PASS"] = json.dumps(test_files)
    inst_dict["PASS_TO_PASS"] = "[]"
    inst_dict["version"] = ""
    inst_dict["environment_setup_commit"] = ""
    inst_dict["hints_text"] = ""
    inst_dict["language"] = lang
    inst_dict["task_type"] = "feature_integration"

    return LongContextInstance.model_validate(inst_dict)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    analyzer = DependencyAnalyzer()
    analyzer._compute_max_depth = lambda edges: 0
    certifier = DifficultyCertifier()
    builder = TaskBuilder()

    instances: list[LongContextInstance] = []
    failures: list[str] = []
    skipped: list[str] = []

    for lang, cfg in SUPPORTED_LANGS.items():
        practice_dir = POLYGLOT_ROOT / lang / "exercises" / "practice"
        if not practice_dir.is_dir():
            print(f"Skipping {lang}: {practice_dir} not found")
            continue

        print(f"\n→ Processing Aider Polyglot / {lang} ({len(list(practice_dir.iterdir()))} exercises)", flush=True)

        for exercise_dir in sorted(practice_dir.iterdir()):
            if not exercise_dir.is_dir():
                continue
            exercise_name = exercise_dir.name

            instructions_path = exercise_dir / ".docs" / "instructions.md"
            if not instructions_path.is_file():
                skipped.append(f"{lang}/{exercise_name}: no instructions")
                continue
            instructions = instructions_path.read_text(errors="replace")

            stub_path = _find_stub(exercise_dir, cfg["ext"])
            if stub_path is None:
                skipped.append(f"{lang}/{exercise_name}: no stub")
                continue

            example_path = _find_file(exercise_dir, cfg["example_names"])
            if example_path is None:
                skipped.append(f"{lang}/{exercise_name}: no example")
                continue

            test_path = _find_test(exercise_dir, cfg["test_suffixes"])

            try:
                dep_graph = analyzer.analyze_repo_directory(
                    repo_root=exercise_dir,
                    exclude_dirs={".git", "node_modules", ".venv", "__pycache__", ".meta"},
                    max_files=100,
                )
            except Exception as e:
                failures.append(f"{lang}/{exercise_name}: dependency analysis failed ({e})")
                continue

            try:
                inst = _build_one(
                    lang, exercise_name, exercise_dir, stub_path, example_path,
                    test_path, instructions, dep_graph, certifier, builder,
                )
                if inst is None:
                    failures.append(f"{lang}/{exercise_name}: build returned None")
                    continue
                instances.append(inst)
                safe_name = inst.instance_id.replace("/", "__").replace(".", "_")
                inst_path = OUTPUT_DIR / f"{safe_name}.json"
                inst_path.write_text(inst.model_dump_json(indent=2) + "\n")
                static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
                if static:
                    print(f"  ✓ {inst.instance_id} -> files={static.files_touched}, gd={static.graph_distance}, C={static.afferent_coupling + static.efferent_coupling}", flush=True)
            except Exception as e:
                failures.append(f"{lang}/{exercise_name}: {e}")

    print(f"\nProcessed {len(instances)} instances; {len(failures)} failures; {len(skipped)} skipped", flush=True)
    if failures:
        print("Failures:", *failures[:20], sep="\n  ")
    if skipped:
        print("Skipped:", *skipped[:20], sep="\n  ")

    quality = []
    for inst in instances:
        static = inst.difficulty_certificate.static_analysis if inst.difficulty_certificate else None
        if static is None:
            continue
        score = composite_score({
            "graph_distance": static.graph_distance,
            "change_entropy": static.change_entropy,
            "afferent_coupling": static.afferent_coupling,
            "efferent_coupling": static.efferent_coupling,
            "files_touched": static.files_touched,
            "num_context_tokens": inst.num_context_tokens,
        })
        if score >= 4:
            quality.append((inst.instance_id, inst.repo, inst.language, score, static.graph_distance, static.change_entropy, static.afferent_coupling + static.efferent_coupling))

    print(f"\nQuality long tasks (score >= 4): {len(quality)} / {len(instances)}", flush=True)
    for q in sorted(quality, key=lambda x: -x[3]):
        print(f"  {q[0]} ({q[1]}) score={q[3]} gd={q[4]} H={q[5]:.2f} C={q[6]}", flush=True)

    summary = {
        "dataset_name": "ahlhbench_polyglot",
        "total_instances": len(instances),
        "quality_long_tasks": len(quality),
        "by_language": {},
    }
    by_lang: dict[str, int] = defaultdict(int)
    for inst in instances:
        by_lang[inst.language] += 1
    summary["by_language"] = dict(by_lang)
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
